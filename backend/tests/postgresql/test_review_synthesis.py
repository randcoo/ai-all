from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
from threading import Event
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.agent_runner.synthesis_contracts import cluster_findings, finding_fingerprint
from app.modules.agent_runner.synthesis_service import ReviewSynthesisService, SynthesisError
from app.modules.agent_runner.final_findings import FinalFindingError, FinalFindingService
from app.modules.provider_credentials.kek import LocalKekProvider
from app.modules.provider_credentials.service import CredentialService
from app.modules.settings.service import SettingsService
from test_review_queue import _create_job, _setup


pytestmark = pytest.mark.usefixtures("enable_execution_gates")


class AcceptingValidator:
    def validate(self, provider_code, secret):
        return None


class FakeAdapter:
    def __init__(self, output):
        self.output = output
        self.raw_output = None
        self.calls = 0
        self.home = None
        self.prompt = None

    def run(self, request):
        self.calls += 1
        self.home = request.provider_home
        self.prompt = request.prompt
        if self.raw_output is not None:
            return self.raw_output
        return json.dumps(self.output)


class BlockingAdapter(FakeAdapter):
    def __init__(self, output):
        super().__init__(output)
        self.started = Event()
        self.release = Event()

    def run(self, request):
        self.started.set()
        if not self.release.wait(timeout=5):
            raise TimeoutError('test adapter timed out')
        return super().run(request)


class TimeoutThenSuccessAdapter(FakeAdapter):
    def __init__(self, output):
        super().__init__(output)
        self.timeouts = 2

    def run(self, request):
        self.calls += 1
        if self.timeouts:
            self.timeouts -= 1
            self.home = request.provider_home
            raise TimeoutError('transient')
        self.calls -= 1
        return super().run(request)


class InvalidThenTimeoutAdapter(FakeAdapter):
    def run(self, request):
        self.calls += 1
        self.home = request.provider_home
        if self.calls == 1:
            return 'not-json'
        raise TimeoutError('transient repair failure')


def _engine(migrated_database):
    runtime_url = make_url(os.environ['NEXA_TEST_POSTGRES_RUNTIME_URL'])
    database_name = make_url(migrated_database).database
    return create_engine(runtime_url.set(database=database_name))


@pytest.fixture(autouse=True)
def clean_synthesis_state(migrated_database):
    engine = _engine(migrated_database)

    def clean():
        with engine.begin() as connection:
            connection.execute(delete(domain.review_synthesis_decisions))
            connection.execute(delete(domain.findings))
            connection.execute(delete(domain.review_task_attempts))
            connection.execute(text('UPDATE integrations.worker_instances SET current_task_id = NULL'))
            connection.execute(delete(domain.review_tasks))
            connection.execute(delete(domain.review_jobs))
            connection.execute(delete(domain.review_plan_items))
            connection.execute(delete(domain.review_plans))
            connection.execute(delete(domain.worker_instances))
            connection.execute(delete(domain.provider_credentials))

    clean()
    yield
    clean()
    engine.dispose()


def _repository(path: Path) -> str:
    path.mkdir(parents=True)
    subprocess.run(['git', 'init', '-q', str(path)], check=True)
    subprocess.run(['git', '-C', str(path), 'config', 'user.email', 'test@example.com'], check=True)
    subprocess.run(['git', '-C', str(path), 'config', 'user.name', 'Test'], check=True)
    (path / 'a.py').write_text('print(1)\n')
    subprocess.run(['git', '-C', str(path), 'add', 'a.py'], check=True)
    subprocess.run(['git', '-C', str(path), 'commit', '-qm', 'fixture'], check=True)
    return subprocess.check_output(
        ['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True
    ).strip()


def _setup_synthesis(engine, tmp_path: Path, adapter):
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)
    with engine.begin() as connection:
        connection.execute(delete(domain.provider_credentials).where(domain.provider_credentials.c.id == ids['credential']))
    credentials = CredentialService(
        engine,
        LocalKekProvider(key=bytes(range(32)), ref='local', version='1'),
        AcceptingValidator(),
    )
    credential = credentials.create(ids['user'], 'qoder', 'sk-synthesis-secret')
    ids['credential'] = credential['id']
    work_root = tmp_path / 'work'
    repository = work_root / 'repository'
    head_sha = _repository(repository)
    job = queue.create_job(
        ids['workspace'], ids['repository'], 7, 'main', head_sha, ids['plan'], ids['user'],
        diff='diff --git a/a.py b/a.py\n+print(1)',
        pr_title='Fixture PR', pr_body='Fixture body',
    )
    worker = queue.register_worker('synthesis-pod', ids['worker_profile'], 'image-1')
    raw = {
        'severity': 'p1', 'issue_type': 'correctness', 'title': 'Invalid input',
        'path': 'a.py', 'line': 1, 'side': 'right', 'body': 'Input is invalid.',
        'suggestion': 'Validate input.', 'translations': None,
        'fingerprint': finding_fingerprint('a.py', 1, 'RIGHT', 'correctness'),
        'possible_duplicate': False,
    }
    first = queue.claim(worker['id'])
    queue.complete_with_findings(first['id'], worker['id'], [raw], {'summary': 'one'}, 'raw', 'one')
    second = queue.claim(worker['id'])
    queue.complete_with_findings(second['id'], worker['id'], [], {'summary': 'clean'}, 'raw', 'clean')
    with engine.connect() as connection:
        finding_id = str(connection.execute(text('SELECT id FROM agent_runner.review_task_findings')).scalar_one())
    cluster = cluster_findings([{**raw, 'id': finding_id}])[0]
    final_id = str(uuid4())
    output = {
        'contract_version': 1, 'job_id': job['id'], 'head_sha': head_sha,
        'summary': 'One confirmed issue.',
        'decisions': [{
            'source_finding_id': finding_id, 'decision': 'accepted',
            'target_final_id': final_id, 'cluster_id': cluster['cluster_id'],
            'rationale': 'Confirmed by the diff.',
        }],
        'final_findings': [{
            'id': final_id, 'severity': 'P1', 'issue_type': 'correctness',
            'title': 'Confirmed title', 'path': 'a.py', 'line': 1, 'side': 'RIGHT',
            'body': 'Confirmed body', 'suggestion': 'Confirmed fix', 'confidence': 0.9,
            'needs_human_review': False, 'source_type': 'task', 'evidence': [],
            'translations': {
                'zh': {'title': '中文标题', 'body': '中文正文', 'suggestion': '中文建议'},
                'ko': {'title': '한국어 제목', 'body': '한국어 본문', 'suggestion': '한국어 제안'},
            },
        }],
    }
    adapter.output = output
    service = ReviewSynthesisService(
        queue, credentials, {'qoder': adapter}, work_root,
    )
    return service, queue, credentials, ids, job, worker, repository, finding_id, final_id


def _disable_synthesis(engine, workspace_id):
    settings = SettingsService(engine)
    state = settings.resolve_flag("agent_runner.synthesis.enabled", workspace_id, "owner")
    settings.set_flag(
        "workspace", workspace_id, "agent_runner.synthesis.enabled", False,
        "disable synthesis", state["etag"], "owner",
    )


def _disable_master(engine):
    settings = SettingsService(engine)
    state = settings.resolve_setting("platform.feature.agent_runner.enabled", None, "owner")
    settings.update_setting(
        "global", None, "platform.feature.agent_runner.enabled", False,
        state["etag"], "owner",
    )


def test_revoked_credential_fails_before_run_creation(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    credentials.revoke(ids['credential'], ids['user'])
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert caught.value.code == 'synthesis.credential_missing'
    assert adapter.calls == 0
    assert service.list_runs(job['id']) == []
    engine.dispose()


@pytest.mark.parametrize("disabled,code", [
    ("synthesis", "feature_flag.synthesis_disabled"),
    ("master", "feature_flag.module_disabled"),
])
def test_disabled_gate_prevents_synthesis_run(migrated_database, tmp_path: Path, disabled, code) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    if disabled == "synthesis":
        _disable_synthesis(engine, job["workspace_id"])
    else:
        _disable_master(engine)
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job["id"], ids["model"], ids["prompt_version"], repository)
    assert caught.value.code == code
    assert adapter.calls == 0
    assert service.list_runs(job["id"]) == []
    engine.dispose()


def test_synthesis_gate_lookup_maps_storage_outage(migrated_database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)

    def unavailable():
        raise SQLAlchemyError("database unavailable")

    monkeypatch.setattr(engine, "connect", unavailable)
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job["id"], ids["model"], ids["prompt_version"], repository)
    assert caught.value.status == 503
    assert caught.value.code == "synthesis.storage_unavailable"
    assert adapter.calls == 0
    engine.dispose()


def test_invalid_output_is_repaired_once_without_partial_findings(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter('not-json')
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    adapter.raw_output = 'not-json'
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert caught.value.code == 'synthesis.output_invalid'
    assert adapter.calls == 2
    run = service.list_runs(job['id'])[0]
    assert run['status'] == 'failed'
    assert run['repair_count'] == 1
    assert run['validation_result']['valid'] is False
    assert run['validation_result']['error_code'] == 'synthesis.output_invalid'
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.findings')).scalar() == 0
        assert connection.execute(text('SELECT count(*) FROM agent_runner.review_synthesis_decisions')).scalar() == 0
    _disable_synthesis(engine, job['workspace_id'])
    manual = service.enable_manual_fallback(job['id'], ids['user'])
    assert manual['manual_synthesis'] is True
    assert manual['synthesis_status'] == 'manual'
    _disable_master(engine)
    with pytest.raises(SynthesisError) as gated:
        service.enable_manual_fallback(job['id'], ids['user'])
    assert gated.value.code == 'feature_flag.module_disabled'
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.review_task_findings')).scalar() == 1
    engine.dispose()


def test_concurrent_synthesis_run_is_rejected(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = BlockingAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    valid_output = adapter.output
    adapter.output = valid_output
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.synthesize, job['id'], ids['model'], ids['prompt_version'], repository)
        assert adapter.started.wait(timeout=2)
        with pytest.raises(SynthesisError) as caught:
            service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
        assert caught.value.code == 'synthesis.already_running'
        adapter.release.set()
        assert future.result(timeout=5)['status'] == 'succeeded'
    engine.dispose()


def test_finding_insert_failure_rolls_back_synthesis_output(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    with engine.begin() as connection:
        connection.execute(text('''
            CREATE FUNCTION reject_synthesis_finding() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'finding insert rejected';
            END;
            $$;
            CREATE TRIGGER reject_synthesis_finding_trigger
            BEFORE INSERT ON agent_runner.findings
            FOR EACH ROW EXECUTE FUNCTION reject_synthesis_finding();
        '''))
    try:
        with pytest.raises(SynthesisError) as caught:
            service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
        assert caught.value.status == 503
        run = service.list_runs(job['id'])[0]
        assert run['status'] == 'failed'
        with engine.connect() as connection:
            assert connection.execute(text('SELECT count(*) FROM agent_runner.findings')).scalar() == 0
            assert connection.execute(text('SELECT count(*) FROM agent_runner.review_synthesis_decisions')).scalar() == 0
            assert connection.execute(text('SELECT count(*) FROM agent_runner.review_finding_clusters')).scalar() == 0
    finally:
        with engine.begin() as connection:
            connection.execute(text('DROP TRIGGER IF EXISTS reject_synthesis_finding_trigger ON agent_runner.findings'))
            connection.execute(text('DROP FUNCTION IF EXISTS reject_synthesis_finding()'))
        engine.dispose()


def test_repository_head_mismatch_fails_before_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    (repository / 'a.py').write_text('print(2)\n')
    subprocess.run(['git', '-C', str(repository), 'commit', '-qam', 'changed'], check=True)
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert caught.value.code == 'synthesis.head_mismatch'
    assert adapter.calls == 0
    assert service.list_runs(job['id']) == []
    engine.dispose()


def test_transient_provider_failures_use_three_attempt_budget(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = TimeoutThenSuccessAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    result = service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert result['status'] == 'succeeded'
    assert result['provider_retry_count'] == 2
    assert adapter.calls == 3
    engine.dispose()


def test_final_finding_etag_edit_and_stale_write(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    findings = FinalFindingService(engine)
    listed = findings.list(job['id'])
    assert len(listed) == 1
    current = findings.get(final_id)
    assert current['version'] == 1
    assert current['etag'].startswith('"')
    assert current['sources'][0]['task_finding_id'] == finding_id
    updated = findings.update(final_id, ids['user'], {'title': 'Human title'}, current['etag'])
    assert updated['title'] == 'Human title'
    assert updated['version'] == 2
    assert updated['status'] == 'pending'
    assert updated['translations'] == {}
    with pytest.raises(FinalFindingError) as caught:
        findings.update(final_id, ids['user'], {'title': 'Stale title'}, current['etag'])
    assert caught.value.status == 409
    assert findings.get(final_id)['title'] == 'Human title'
    engine.dispose()


def test_final_finding_decisions_require_translations_and_do_not_publish(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    findings = FinalFindingService(engine)
    current = findings.get(final_id)
    approved = findings.decide(final_id, ids['user'], 'approved', 'Confirmed', current['etag'])
    assert approved['status'] == 'approved'
    assert approved['github_comment_id'] is None
    changed = findings.decide(final_id, ids['user'], 'request_changes', 'Tighten wording', approved['etag'])
    assert changed['status'] == 'changes_requested'
    edited = findings.update(final_id, ids['user'], {'body': 'Updated body'}, changed['etag'])
    with pytest.raises(FinalFindingError) as caught:
        findings.decide(final_id, ids['user'], 'approved', None, edited['etag'])
    assert caught.value.code == 'final_finding.translations_missing'
    with engine.connect() as connection:
        audit = connection.execute(text("SELECT metadata::text FROM platform.audit_events WHERE action = 'final_finding.request_changes' AND target_id = :finding_id"), {'finding_id': final_id}).scalar_one()
    assert job['id'] in audit
    assert 'Tighten wording' in audit
    assert 'sk-synthesis-secret' not in audit
    engine.dispose()


def test_manual_final_finding_retains_explicit_sources(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    adapter.raw_output = 'not-json'
    with pytest.raises(SynthesisError):
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    service.enable_manual_fallback(job['id'], ids['user'])
    findings = FinalFindingService(engine)
    manual = findings.create_manual(job['id'], ids['user'], {
        'severity': 'p1', 'issue_type': 'correctness', 'title': 'Manual title',
        'path': 'a.py', 'line': 1, 'side': 'right', 'body': 'Manual body',
        'suggestion': 'Manual fix', 'source_finding_ids': [finding_id],
        'rationale': 'Human confirmed raw evidence.',
    })
    assert manual['source_type'] == 'manual'
    assert manual['synthesis_run_id'] is None
    assert manual['status'] == 'pending'
    assert manual['sources'][0]['task_finding_id'] == finding_id
    engine.dispose()


def test_published_final_finding_is_terminal(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.findings SET status = 'published' WHERE id = :id"), {'id': final_id})
    findings = FinalFindingService(engine)
    current = findings.get(final_id)
    with pytest.raises(FinalFindingError) as caught:
        findings.update(final_id, ids['user'], {'title': 'Changed'}, current['etag'])
    assert caught.value.code == 'final_finding.terminal'
    engine.dispose()


def test_dirty_repository_fails_before_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    (repository / 'a.py').write_text('print(2)\n')
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert caught.value.code == 'synthesis.repository_dirty'
    assert adapter.calls == 0
    assert service.list_runs(job['id']) == []
    engine.dispose()


def test_required_task_failure_can_enable_manual_fallback(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)
    job = _create_job(queue, ids)
    worker = queue.register_worker('failed-required-pod', ids['worker_profile'], 'image-1')
    task = queue.claim(worker['id'])
    queue.fail(task['id'], worker['id'], 'permanent', 'provider.output_invalid')
    service = ReviewSynthesisService(queue, None, {}, tmp_path / 'work')
    manual = service.enable_manual_fallback(job['id'], ids['user'])
    assert manual['status'] == 'partial_failed'
    assert manual['manual_synthesis'] is True
    assert manual['synthesis_status'] == 'manual'
    engine.dispose()


def test_repair_shares_the_three_attempt_provider_budget(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = InvalidThenTimeoutAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert caught.value.code == 'synthesis.provider_timeout'
    assert adapter.calls == 3
    run = service.list_runs(job['id'])[0]
    assert run['provider_retry_count'] == 1
    assert run['repair_count'] == 1
    engine.dispose()


def test_post_commit_read_failure_does_not_mark_success_as_failed(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)

    def unavailable(_run_id):
        raise SynthesisError(503, 'synthesis.storage_unavailable', 'Read unavailable')

    service.get_run = unavailable
    with pytest.raises(SynthesisError):
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert queue.get_job(job['id'])['status'] == 'completed'
    assert queue.get_job(job['id'])['synthesis_status'] == 'succeeded'
    assert service.list_runs(job['id'])[0]['status'] == 'succeeded'
    engine.dispose()


def test_optional_running_task_blocks_synthesis(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue, optional_second=True)
    job = _create_job(queue, ids)
    worker = queue.register_worker('optional-running-pod', ids['worker_profile'], 'image-1')
    task = queue.claim(worker['id'])
    queue.complete_with_findings(task['id'], worker['id'], [], {'summary': 'done'}, 'raw', 'done')
    assert queue.get_job(job['id'])['status'] == 'aggregating'
    service = ReviewSynthesisService(queue, None, {}, tmp_path / 'work')
    with pytest.raises(SynthesisError) as caught:
        service.synthesize(job['id'], ids['model'], ids['prompt_version'], tmp_path / 'missing')
    assert caught.value.code == 'synthesis.task_incomplete'
    assert service.list_runs(job['id']) == []
    engine.dispose()


def test_synthesis_persists_final_findings_and_lineage(migrated_database, tmp_path: Path) -> None:
    engine = _engine(migrated_database)
    adapter = FakeAdapter({})
    service, queue, credentials, ids, job, worker, repository, finding_id, final_id = _setup_synthesis(engine, tmp_path, adapter)
    result = service.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    assert result['status'] == 'succeeded'
    assert 'input_snapshot' not in result
    assert 'output' not in result
    assert 'raw_output' not in result
    assert adapter.calls == 1
    assert adapter.home is not None and not adapter.home.exists()
    assert 'Fixture PR' in adapter.prompt and 'Fixture body' in adapter.prompt
    assert queue.get_job(job['id'])['synthesis_status'] == 'succeeded'
    with engine.connect() as connection:
        stored = connection.execute(text('SELECT id, source_type, version FROM agent_runner.findings')).one()
        decision = connection.execute(text('SELECT task_finding_id, target_final_id FROM agent_runner.review_synthesis_decisions')).one()
        cluster_count = connection.execute(text('SELECT count(*) FROM agent_runner.review_finding_clusters')).scalar()
        source_count = connection.execute(text('SELECT count(*) FROM agent_runner.review_finding_cluster_sources')).scalar()
        audit = connection.execute(text("SELECT metadata::text FROM platform.audit_events WHERE action = 'review_synthesis.succeeded' AND target_id = :job_id"), {'job_id': job['id']}).scalar_one()
    assert str(stored[0]) == final_id
    assert stored[1] == 'task' and stored[2] == 1
    assert str(decision[0]) == finding_id and str(decision[1]) == final_id
    assert cluster_count == 1 and source_count == 1
    assert 'provider_code' in audit and 'model_profile_id' in audit
    assert 'provider_credential_id' in audit and 'prompt_version_id' in audit
    assert 'input_hash' in audit and 'output_hash' in audit
    assert 'provider_retry_count' in audit and 'repair_count' in audit
    assert 'validation_result' in audit
    assert 'sk-synthesis-secret' not in audit
    engine.dispose()

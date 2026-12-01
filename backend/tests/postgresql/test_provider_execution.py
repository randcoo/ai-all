from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from threading import Event
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, text, update

from app.db import schema as domain
from app.modules.agent_runner.feature_gates import FeatureGateError, FeatureGateService
from app.modules.agent_runner.provider_execution import ProviderExecutionError, ProviderExecutionService
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.provider_credentials.kek import LocalKekProvider
from app.modules.provider_credentials.service import CredentialService
from app.modules.settings.service import SettingsService
from test_review_queue import _create_job, _published_skill, _setup, _skill_plan


pytestmark = pytest.mark.usefixtures("enable_execution_gates")


class AcceptingValidator:
    def validate(self, provider_code, secret):
        return None


@pytest.fixture(autouse=True)
def clean_execution_state(migrated_database):
    engine = create_engine(migrated_database)

    def clean():
        with engine.begin() as connection:
            connection.execute(delete(domain.review_task_attempts))
            connection.execute(update(domain.worker_instances).values(current_task_id=None))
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


class FakeAdapter:
    def __init__(self, raw_output):
        self.raw_output = raw_output
        self.calls = 0
        self.home = None
        self.env = None

    def run(self, request):
        self.calls += 1
        self.home = request.provider_home
        self.env = request.env
        return self.raw_output


class BlockingAdapter(FakeAdapter):
    def __init__(self):
        super().__init__('{"summary":"ok","findings":[]}')
        self.started = Event()
        self.release = Event()

    def run(self, request):
        self.calls += 1
        self.home = request.provider_home
        self.env = request.env
        self.started.set()
        if not self.release.wait(timeout=5):
            raise TimeoutError('test adapter timed out')
        return self.raw_output


def _execution_setup(engine, tmp_path: Path, adapter, skill_root: Path | None = None):
    queue = ReviewQueueService(engine, skill_root=skill_root)
    ids = _setup(engine, queue)
    with engine.begin() as connection:
        connection.execute(delete(domain.provider_credentials).where(domain.provider_credentials.c.id == ids['credential']))
    credentials = CredentialService(engine, LocalKekProvider(key=bytes(range(32)), ref='local', version='1'), AcceptingValidator())
    credential = credentials.create(ids['user'], 'qoder', 'sk-execution-secret')
    ids['credential'] = credential['id']
    if skill_root is None:
        job = _create_job(queue, ids)
    else:
        published, source = _published_skill(engine, skill_root, ids['workspace'])
        plan = _skill_plan(queue, ids, published['id'])
        job = queue.create_job(
            ids['workspace'], ids['repository'], 7, 'main', 'a' * 40, plan['id'], ids['user'],
            diff='diff --git a/a.py b/a.py\n+print(1)',
        )
        shutil.rmtree(source)
    worker = queue.register_worker('execution-pod', ids['worker_profile'], 'image-1')
    task = queue.claim(worker['id'])
    work_root = tmp_path / 'work'
    repository = work_root / 'repository'
    repository.mkdir(parents=True)
    (repository / 'a.py').write_text('print(1)\n')
    executor = ProviderExecutionService(queue, credentials, {'qoder': adapter}, work_root, heartbeat_seconds=0.05)
    return queue, credentials, job, worker, task, repository, executor


def test_execution_persists_findings_and_cleans_home(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    raw = json_review()
    adapter = FakeAdapter(raw)
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    result = executor.execute(task['id'], worker['id'], repository)
    assert result['status'] == 'completed'
    assert adapter.calls == 1
    assert adapter.home is not None and not adapter.home.exists()
    assert adapter.env['QODER_PERSONAL_ACCESS_TOKEN'] == 'sk-execution-secret'
    with engine.connect() as connection:
        finding = connection.execute(text('SELECT issue_type, fingerprint FROM agent_runner.review_task_findings')).one()
        audit = connection.execute(text("SELECT metadata::text FROM platform.audit_events WHERE action = 'provider_execution.succeeded'")).scalar()
    assert finding[0] == 'correctness'
    assert finding[1].startswith('sha256:')
    assert 'sk-execution-secret' not in audit
    assert 'Input is invalid' not in audit
    with pytest.raises(ProviderExecutionError) as duplicate:
        executor.execute(task['id'], worker['id'], repository)
    assert duplicate.value.code == 'execution.task_not_running'
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.review_task_findings')).scalar() == 1
    engine.dispose()


def test_execution_materializes_snapshotted_skill_and_cleans_home(migrated_database, tmp_path: Path) -> None:
    class InspectingAdapter(FakeAdapter):
        def run(self, request):
            self.calls += 1
            self.home = request.provider_home
            self.env = request.env
            path = request.provider_home / 'skills' / 'correctness-review' / 'SKILL.md'
            self.skill_content = path.read_text() if path.is_file() else None
            self.prompt = request.prompt
            return self.raw_output

    engine = create_engine(migrated_database)
    adapter = InspectingAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(
        engine, tmp_path, adapter, skill_root=tmp_path / 'bundles',
    )
    result = executor.execute(task['id'], worker['id'], repository)
    assert result['status'] == 'completed'
    assert adapter.skill_content is not None
    assert 'name: correctness-review' in adapter.skill_content
    assert '# Review\nRead only.\n' in adapter.skill_content
    assert 'correctness-review' in adapter.prompt
    assert adapter.home is not None and not adapter.home.exists()
    with engine.connect() as connection:
        audit = connection.execute(text(
            "SELECT metadata::text FROM platform.audit_events WHERE action = 'provider_execution.succeeded' AND target_id = :id"
        ), {'id': task['id']}).scalar_one()
    assert task['skill_version_id'] in audit and 'correctness-review' not in audit
    assert 'Read only.' not in audit
    engine.dispose()


@pytest.mark.parametrize("mutation,code", [
    ("incomplete", "execution.skill_snapshot_incomplete"),
    ("tampered", "execution.skill_snapshot_invalid"),
    ("malformed", "execution.skill_snapshot_invalid"),
])
def test_invalid_skill_snapshot_fails_before_provider_call(migrated_database, tmp_path: Path, mutation, code) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(
        engine, tmp_path, adapter, skill_root=tmp_path / 'bundles',
    )
    original = queue.get_task

    def altered(task_id):
        current = original(task_id)
        if task_id == task['id']:
            if mutation == 'incomplete':
                current['skill_snapshot'].pop('skill_entries')
            elif mutation == 'malformed':
                current['skill_snapshot']['skill_entries'] = 42
            else:
                current['skill_snapshot']['skill_entries'][0]['content'] = 'tampered\n'
        return current

    queue.get_task = altered
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], repository)
    assert caught.value.code == code
    assert adapter.calls == 0
    assert queue.get_task(task['id'])['status'] == 'failed'
    assert list((executor.work_root / 'provider-homes').iterdir()) == []
    engine.dispose()


def test_disabled_review_fails_before_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    settings = SettingsService(engine)
    state = settings.resolve_flag("agent_runner.review.enabled", job["workspace_id"], "owner")
    settings.set_flag(
        "workspace", job["workspace_id"], "agent_runner.review.enabled", False,
        "disable execution", state["etag"], "owner",
    )
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task["id"], worker["id"], repository)
    assert caught.value.code == "feature_flag.review_disabled"
    assert adapter.calls == 0
    assert queue.get_task(task["id"])["status"] == "failed"
    home_root = executor.work_root / "provider-homes"
    assert not home_root.exists() or list(home_root.iterdir()) == []
    engine.dispose()


def test_review_disabled_during_preparation_prevents_provider_call(migrated_database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    original_prompt = executor._prompt

    def disable_during_prompt(*args, **kwargs):
        prompt = original_prompt(*args, **kwargs)
        settings = SettingsService(engine)
        state = settings.resolve_flag("agent_runner.review.enabled", job["workspace_id"], "owner")
        settings.set_flag(
            "workspace", job["workspace_id"], "agent_runner.review.enabled", False,
            "disable during preparation", state["etag"], "owner",
        )
        return prompt

    monkeypatch.setattr(executor, "_prompt", disable_during_prompt)
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task["id"], worker["id"], repository)
    assert caught.value.code == "feature_flag.review_disabled"
    assert adapter.calls == 0
    engine.dispose()


def test_gate_storage_outage_is_transient(migrated_database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)

    def unavailable(*args, **kwargs):
        raise FeatureGateError(503, "feature_gates.unavailable", "storage unavailable")

    monkeypatch.setattr(FeatureGateService, "review_snapshot", unavailable)
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task["id"], worker["id"], repository)
    assert caught.value.code == "feature_gates.unavailable"
    failed = queue.get_task(task["id"])
    assert failed["status"] == "queued"
    assert failed["last_error_class"] == "transient"
    assert failed["auto_retry_remaining"] == 2
    assert adapter.calls == 0
    engine.dispose()


def test_revoked_credential_fails_without_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    credentials.revoke(task['provider_credential_id'], task['credential_owner_user_id'])
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], repository)
    assert caught.value.code == 'credential.revoked'
    assert adapter.calls == 0
    assert queue.get_task(task['id'])['status'] == 'failed'
    engine.dispose()


def test_invalid_provider_output_fails_without_findings(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter('not-json')
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], repository)
    assert caught.value.code == 'provider.output_invalid'
    assert queue.get_task(task['id'])['status'] == 'failed'
    assert adapter.home is not None and not adapter.home.exists()
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.review_task_findings')).scalar() == 0
    engine.dispose()


def test_heartbeat_extends_lease_during_execution(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = BlockingAdapter()
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    before = queue.get_task(task['id'])['lease_expires_at']
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(executor.execute, task['id'], worker['id'], repository)
        assert adapter.started.wait(timeout=2)
        Event().wait(0.18)
        during = queue.get_task(task['id'])['lease_expires_at']
        assert datetime.fromisoformat(during) > datetime.fromisoformat(before)
        adapter.release.set()
        assert future.result(timeout=5)['status'] == 'completed'
    engine.dispose()


def test_unsafe_repository_path_fails_before_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    outside = tmp_path / 'outside'
    outside.mkdir()
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], outside)
    assert caught.value.code == 'execution.repository_outside_work_root'
    assert adapter.calls == 0
    assert queue.get_task(task['id'])['status'] == 'failed'
    engine.dispose()


def test_repository_symlink_escape_fails_before_provider_call(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    outside = tmp_path / 'outside.py'
    outside.write_text('secret')
    (repository / 'escape.py').symlink_to(outside)
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], repository)
    assert caught.value.code == 'execution.repository_symlink_escape'
    assert adapter.calls == 0
    engine.dispose()


def test_timeout_is_transient_and_home_is_cleaned(migrated_database, tmp_path: Path) -> None:
    class TimeoutAdapter(FakeAdapter):
        def run(self, request):
            self.home = request.provider_home
            raise TimeoutError('timeout')

    engine = create_engine(migrated_database)
    adapter = TimeoutAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    with pytest.raises(ProviderExecutionError) as caught:
        executor.execute(task['id'], worker['id'], repository)
    assert caught.value.code == 'execution.provider_timeout'
    failed = queue.get_task(task['id'])
    assert failed['last_error_class'] == 'transient'
    assert failed['status'] == 'queued'
    assert failed['auto_retry_remaining'] == 2
    assert not adapter.home.exists()
    engine.dispose()


def test_finding_insert_failure_rolls_back_task_completion(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    adapter = FakeAdapter(json_review())
    queue, credentials, job, worker, task, repository, executor = _execution_setup(engine, tmp_path, adapter)
    with engine.begin() as connection:
        connection.execute(text('''
            CREATE FUNCTION reject_test_finding() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'finding insert rejected';
            END;
            $$;
            CREATE TRIGGER reject_test_finding_trigger
            BEFORE INSERT ON agent_runner.review_task_findings
            FOR EACH ROW EXECUTE FUNCTION reject_test_finding();
        '''))
    try:
        with pytest.raises(ReviewQueueError) as caught:
            executor.execute(task['id'], worker['id'], repository)
        assert caught.value.status == 503
        assert queue.get_task(task['id'])['status'] == 'running'
        with engine.connect() as connection:
            assert connection.execute(text('SELECT count(*) FROM agent_runner.review_task_findings')).scalar() == 0
            attempt = connection.execute(text('SELECT status FROM agent_runner.review_task_attempts WHERE task_id = :id'), {'id': task['id']}).scalar()
        assert attempt == 'running'
    finally:
        with engine.begin() as connection:
            connection.execute(text('DROP TRIGGER IF EXISTS reject_test_finding_trigger ON agent_runner.review_task_findings'))
            connection.execute(text('DROP FUNCTION IF EXISTS reject_test_finding()'))
        engine.dispose()


def json_review():
    return json.dumps({
        'summary': 'One finding.',
        'findings': [{
            'severity': 'P1', 'issue_type': 'correctness', 'title': 'Invalid input',
            'path': 'a.py', 'line': 1, 'side': 'RIGHT', 'body': 'Input is invalid.',
            'suggestion': 'Validate input.',
            'translations': {
                'zh': {'title': '输入无效', 'body': '输入无效。', 'suggestion': '验证输入。'},
                'ko': {'title': '잘못된 입력', 'body': '입력이 잘못되었습니다.', 'suggestion': '입력을 검증하세요.'},
            },
        }],
    })

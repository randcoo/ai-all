from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, text

from app.db import schema as domain
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.agent_runner.skill_bundles import SkillBundleService


pytestmark = pytest.mark.usefixtures("enable_execution_gates")


@pytest.fixture(autouse=True)
def clean_queue_state(migrated_database):
    engine = create_engine(migrated_database)

    def clean():
        with engine.begin() as connection:
            connection.execute(text('DELETE FROM agent_runner.review_task_attempts'))
            connection.execute(text('UPDATE integrations.worker_instances SET current_task_id = NULL'))
            connection.execute(text('DELETE FROM agent_runner.review_tasks'))
            connection.execute(text('DELETE FROM agent_runner.review_jobs'))
            connection.execute(text('DELETE FROM agent_runner.review_plan_items'))
            connection.execute(text('DELETE FROM agent_runner.review_plans'))
            connection.execute(text('DELETE FROM integrations.worker_instances'))

    clean()
    yield
    clean()
    engine.dispose()


def _setup(engine, service, optional_second=False):
    ids = {name: str(uuid4()) for name in ('workspace', 'user', 'credential', 'model', 'prompt', 'prompt_version', 'worker_profile', 'enterprise', 'repository', 'plan')}
    now = datetime.now(timezone.utc)
    checksum = 'sha256:' + 'a' * 64
    manifest = {
        'kind': 'PromptTemplate', 'schema_version': 1, 'key': 'review-default', 'version': 1,
        'status': 'published', 'variables': {
            'repository': {'type': 'string', 'required': True},
            'pull_request_number': {'type': 'integer', 'required': True},
            'diff': {'type': 'string', 'required': True},
        }, 'content': 'Review {{repository}} #{{pull_request_number}}\n{{diff}}',
    }
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(id=ids['workspace'], slug=f'queue-{ids["workspace"]}', name='Queue'))
        connection.execute(insert(domain.users).values(id=ids['user'], email=f'queue-{ids["user"]}@example.com', display_name='Queue'))
        connection.execute(insert(domain.provider_credentials).values(
            id=ids['credential'], user_id=ids['user'], provider_code='qoder', version=1,
            ciphertext=b'ciphertext', nonce=b'nonce', wrapped_dek=b'wrapped', kek_ref='local',
            kek_version='1', kek_material_id='material', aead='AES-256-GCM', format_version=1,
            dek_id=uuid4(), status='active', created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.model_profiles).values(
            id=ids['model'], workspace_id=ids['workspace'], provider_code='qoder', name='Default',
            model_id='qoder-model', parameters={'temperature': 0.1}, created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.prompt_templates).values(
            id=ids['prompt'], workspace_id=ids['workspace'], key='review-default', name='Default',
            description='Review', created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.prompt_template_versions).values(
            id=ids['prompt_version'], template_id=ids['prompt'], version=1, status='published',
            manifest=manifest, checksum=checksum, created_at=now, published_at=now,
        ))
        connection.execute(insert(domain.worker_profiles).values(
            id=ids['worker_profile'], workspace_id=ids['workspace'], name='Reviewer',
            default_model_profile_id=ids['model'], default_prompt_version_id=ids['prompt_version'],
            created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.github_enterprise_instances).values(
            id=ids['enterprise'], host=f'queue-{ids["enterprise"]}.example.com', display_name='GHES',
            created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.repositories).values(
            id=ids['repository'], workspace_id=ids['workspace'], enterprise_instance_id=ids['enterprise'],
            github_repo_id=9001, owner='example', name='repository', full_name='example/repository',
            default_branch='main', access_mode='read_only', created_at=now, updated_at=now,
        ))
    plan = service.create_plan(ids['workspace'], 'default-plan', 'Default', 'Default plan')
    ids['plan'] = plan['id']
    service.add_plan_item(plan['id'], ids['workspace'], 'correctness', True, 1, ids['worker_profile'], ids['model'], ids['prompt_version'])
    service.add_plan_item(plan['id'], ids['workspace'], 'tests', not optional_second, 2, ids['worker_profile'], ids['model'], ids['prompt_version'])
    return ids


def _create_job(service, ids):
    return service.create_job(
        ids['workspace'], ids['repository'], 7, 'main', 'a' * 40, ids['plan'], ids['user'],
        diff='diff --git a/a.py b/a.py\n+print(1)',
    )


def _skill_manifest() -> dict:
    return {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review", "version": 1, "status": "draft",
        "skills": [{"name": "correctness-review", "entry": "SKILL.md", "invocation": "automatic"}],
        "tools": {"mode": "allowlist", "allow": ["Read", "Grep", "Glob"]},
        "mcp_servers": {"mode": "allowlist", "allow": []},
        "provider_adaptations": {
            "qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"},
            "codex": {"permission_profile": "nexa-review", "sandbox": "read-only", "approval_policy": "never", "structured_output": "output_schema", "session_mode": "ephemeral"},
        },
        "compatibility": {
            "providers": ["qoder", "codex"], "required_capabilities": ["structured_output", "repository_read"],
            "forbidden_capabilities": ["write", "command_network"],
        },
    }


def _published_skill(engine, root, workspace_id):
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\nRead only.\n")
    service = SkillBundleService(engine, root)
    bundle = service.create(workspace_id, "read-only-review", "Review", "Read-only review", str(source), _skill_manifest())
    draft = service.list_versions(bundle["id"], workspace_id)[0]
    return service.publish(draft["id"], workspace_id, draft["etag"]), source


def _skill_plan(service, ids, skill_version_id):
    plan = service.create_plan(ids["workspace"], f"skill-{uuid4()}", "Skill", "Skill plan")
    service.add_plan_item(
        plan["id"], ids["workspace"], "correctness", True, 1,
        ids["worker_profile"], ids["model"], ids["prompt_version"], skill_version_id,
    )
    return plan


def test_plan_job_and_task_snapshots_are_immutable(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = ReviewQueueService(engine)
    ids = _setup(engine, service)
    job = _create_job(service, ids)
    tasks = service.list_tasks(job['id'])
    assert len(tasks) == 2
    assert tasks[0]['prompt_snapshot']['resolved_variables']['repository'] == 'example/repository'
    assert tasks[0]['credential_version'] == 1
    assert 'secret' not in tasks[0]['config_snapshot']

    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.model_profiles SET model_id = 'changed' WHERE id = :id"), {'id': ids['model']})
    assert service.list_tasks(job['id'])[0]['config_snapshot']['model_id'] == 'qoder-model'
    engine.dispose()


def test_job_snapshot_includes_pr_title_and_body(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = ReviewQueueService(engine)
    ids = _setup(engine, service)
    job = service.create_job(
        ids['workspace'], ids['repository'], 7, 'main', 'a' * 40, ids['plan'], ids['user'],
        diff='diff --git a/a.py b/a.py\n+print(1)',
        pr_title='Fix zero divisor', pr_body='Handle divisor == 0.',
    )
    snapshot = service.get_job(job['id'])['request_snapshot']
    assert snapshot['pull_request'] == 7
    assert snapshot['title'] == 'Fix zero divisor'
    assert snapshot['body'] == 'Handle divisor == 0.'
    engine.dispose()


def test_concurrent_claims_heartbeat_recovery_and_retry(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = ReviewQueueService(engine)
    ids = _setup(engine, service)
    _create_job(service, ids)
    first_worker = service.register_worker('pod-a', ids['worker_profile'], 'image-1')
    second_worker = service.register_worker('pod-b', ids['worker_profile'], 'image-1')

    def claim(worker_id):
        return ReviewQueueService(create_engine(migrated_database)).claim(worker_id)

    with ThreadPoolExecutor(max_workers=2) as executor:
        claims = list(executor.map(claim, [first_worker['id'], second_worker['id']]))
    assert all(claim is not None for claim in claims)
    assert claims[0]['id'] != claims[1]['id']
    assert service.claim(first_worker['id']) is None

    with pytest.raises(ReviewQueueError) as wrong_worker:
        service.heartbeat(second_worker['id'], claims[0]['id'])
    assert wrong_worker.value.status == 409

    task = claims[0]
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.review_tasks SET lease_expires_at = :now WHERE id = :id"), {'now': datetime.now(timezone.utc) - timedelta(seconds=1), 'id': task['id']})
    recovered = service.reap()
    assert recovered == 1
    refreshed = service.get_task(task['id'])
    assert refreshed['status'] == 'queued'
    assert refreshed['auto_retry_remaining'] == 2
    restarted = service.register_worker('pod-a', ids['worker_profile'], 'image-2')
    assert restarted['id'] == first_worker['id']

    reclaimed = service.claim(first_worker['id'])
    assert reclaimed['id'] == task['id']
    service.fail(task['id'], first_worker['id'], 'permanent', 'invalid result')
    service.retry(task['id'], 'owner')
    refreshed = service.get_task(task['id'])
    assert refreshed['status'] == 'queued'
    assert refreshed['auto_retry_remaining'] == 3
    engine.dispose()


def test_job_snapshot_captures_immutable_skill_entries(migrated_database, tmp_path) -> None:
    engine = create_engine(migrated_database)
    root = tmp_path / "bundles"
    queue = ReviewQueueService(engine, skill_root=root)
    ids = _setup(engine, queue)
    published, source = _published_skill(engine, root, ids["workspace"])
    plan = _skill_plan(queue, ids, published["id"])

    job = queue.create_job(
        ids["workspace"], ids["repository"], 7, "main", "a" * 40, plan["id"], ids["user"], "diff",
    )
    snapshot = queue.list_tasks(job["id"])[0]["skill_snapshot"]
    content = "# Review\nRead only.\n"
    assert snapshot["skill_entries"] == [{
        "name": "correctness-review", "entry": "SKILL.md", "invocation": "automatic",
        "content": content, "content_checksum": "sha256:" + hashlib.sha256(content.encode()).hexdigest(),
    }]
    assert snapshot["skill_entries"][0]["content_checksum"].startswith("sha256:")
    assert "source_uri" not in snapshot

    (source / "SKILL.md").write_text("changed after Job creation\n")
    assert queue.get_task(queue.list_tasks(job["id"])[0]["id"])["skill_snapshot"] == snapshot
    engine.dispose()


def test_job_creation_rejects_skill_source_drift_atomically(migrated_database, tmp_path) -> None:
    engine = create_engine(migrated_database)
    root = tmp_path / "bundles"
    queue = ReviewQueueService(engine, skill_root=root)
    ids = _setup(engine, queue)
    published, source = _published_skill(engine, root, ids["workspace"])
    plan = _skill_plan(queue, ids, published["id"])
    (source / "SKILL.md").write_text("drifted before Job creation\n")

    with pytest.raises(ReviewQueueError) as caught:
        queue.create_job(
            ids["workspace"], ids["repository"], 7, "main", "a" * 40, plan["id"], ids["user"], "diff",
        )
    assert caught.value.code == "skill_bundle.source_changed"
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM agent_runner.review_jobs")).scalar_one() == 0
    engine.dispose()


def test_worker_can_restart_and_stale_workers_are_reaped(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = ReviewQueueService(engine)
    worker = service.register_worker('reviewer-0', None, 'image-1')
    service.heartbeat(worker['id'], None)
    service.stop_worker(worker['id'])
    restarted = service.register_worker('reviewer-0', None, 'image-2')
    assert restarted['id'] == worker['id']
    assert restarted['status'] == 'online'
    service.stop_worker(worker['id'])
    assert service.heartbeat(worker['id'], None)['status'] == 'online'

    stale = service.register_worker('reviewer-stale', None, 'image-1')
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE integrations.worker_instances SET last_heartbeat_at = :now WHERE id = :id"
        ), {'now': datetime.now(timezone.utc) - timedelta(seconds=300), 'id': stale['id']})
    assert service.reap_workers(120) == 1
    with engine.connect() as connection:
        status = connection.execute(text(
            "SELECT status FROM integrations.worker_instances WHERE id = :id"
        ), {'id': stale['id']}).scalar_one()
    assert status == 'offline'
    engine.dispose()


def test_complete_with_findings_is_atomic_and_idempotent(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = ReviewQueueService(engine)
    ids = _setup(engine, service)
    job = _create_job(service, ids)
    worker = service.register_worker('pod-findings', ids['worker_profile'], 'image-1')
    task = service.claim(worker['id'])
    finding = {
        'severity': 'p1', 'issue_type': 'correctness', 'title': 'Invalid input',
        'path': 'src/a.py', 'line': 4, 'side': 'right', 'body': 'Input is invalid.',
        'suggestion': 'Validate input.', 'translations': None,
        'fingerprint': 'sha256:' + 'b' * 64, 'possible_duplicate': False,
    }
    completed = service.complete_with_findings(task['id'], worker['id'], [finding], {'summary': 'one'}, 'raw', 'one')
    assert completed['status'] == 'completed'
    with engine.connect() as connection:
        stored = connection.execute(text('SELECT task_id, issue_type FROM agent_runner.review_task_findings')).all()
    assert len(stored) == 1 and stored[0][1] == 'correctness'
    with pytest.raises(ReviewQueueError):
        service.complete_with_findings(task['id'], worker['id'], [finding], {'summary': 'one'}, 'raw', 'one')
    engine.dispose()

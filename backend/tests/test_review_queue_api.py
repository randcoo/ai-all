import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.agent_runner.review_queue_router as queue_router
from app.modules.agent_runner.review_queue import ReviewQueueError, is_remediation_pull_request


PREFIX = '/api/agent-runner/v1'


class FakeService:
    def create_plan(self, workspace_id, key, name, description, request_id=None):
        return {'id': 'plan-1', 'workspace_id': workspace_id, 'key': key}

    def add_plan_item(self, plan_id, workspace_id, role, required, order, worker_profile_id, model_profile_id, prompt_version_id=None, skill_version_id=None, request_id=None):
        return {'id': 'item-1', 'plan_id': plan_id, 'role': role}

    def create_job(self, workspace_id, repository_id, pr_number, base_branch, head_sha, plan_id, creator_user_id, diff, mode='standard', custom_prompt=None, source='api', request_id=None, pr_title='', pr_body='', automation_created=False):
        return {'id': 'job-1', 'workspace_id': workspace_id, 'creator_user_id': creator_user_id, 'status': 'queued', 'automation_created': automation_created}

    def get_job(self, job_id):
        return {'id': job_id, 'status': 'queued'}

    def list_tasks(self, job_id):
        return [{'id': 'task-1', 'job_id': job_id, 'status': 'queued'}]

    def register_worker(self, pod_name, worker_profile_id, image_version, request_id=None):
        return {'id': 'worker-1', 'pod_name': pod_name, 'status': 'online'}

    def claim(self, worker_id):
        return {'id': 'task-1', 'worker_id': worker_id, 'status': 'running'}

    def heartbeat(self, worker_id, task_id):
        return {'id': task_id, 'status': 'running'}

    def complete(self, task_id, worker_id, result, raw_output=None, summary=None, request_id=None):
        return {'id': task_id, 'status': 'completed'}

    def fail(self, task_id, worker_id, error_class, error, request_id=None):
        return {'id': task_id, 'status': 'queued'}

    def retry(self, task_id, actor, request_id=None):
        return {'id': task_id, 'status': 'queued'}

    def reap(self):
        return 1


@pytest.fixture(autouse=True)
def clear_overrides(monkeypatch):
    monkeypatch.setenv('BOOTSTRAP_USER_ID', 'bootstrap-user')
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch):
    monkeypatch.setattr(main, 'API_KEY', 'test-key')
    monkeypatch.setattr(security, 'API_KEY', 'test-key')
    monkeypatch.setattr(main, 'WORKER_ENABLED', False)
    monkeypatch.setattr(main, 'GITHUB_POLL_ENABLED', False)
    monkeypatch.setattr(main, 'init_db', lambda: None)
    monkeypatch.setattr(main, 'requeue_running_jobs', lambda: None)
    monkeypatch.setattr(main, 'recover_interrupted_publications', lambda: None)
    main.app.dependency_overrides[queue_router.get_review_queue_service] = lambda: FakeService()
    return TestClient(main.app)


def test_create_job_requires_auth_and_uses_trusted_identity(monkeypatch) -> None:
    payload = {
        'repository_id': 'repository-1', 'pr_number': 7, 'base_branch': 'main',
        'head_sha': 'a' * 40, 'plan_id': 'plan-1', 'diff': 'diff',
    }
    with _client(monkeypatch) as client:
        unauthorized = client.post(f'{PREFIX}/workspaces/workspace-1/review-jobs', json=payload)
        created = client.post(f'{PREFIX}/workspaces/workspace-1/review-jobs', json={**payload, 'creator_user_id': 'client-controlled'}, headers={'X-API-Key': 'test-key'})
    assert unauthorized.status_code == 401
    assert created.status_code == 200
    assert created.json()['creator_user_id'] == 'bootstrap-user'


def test_remediation_pr_is_recognized_without_caller_opt_in() -> None:
    assert is_remediation_pull_request(pr_body='<!-- nexa:remediation -->\n\nAutomated remediation') is True
    assert is_remediation_pull_request(branch_name='nexa/remediation/abc') is True
    assert is_remediation_pull_request(pr_body='human wrote this') is False
    assert is_remediation_pull_request(branch_name='feature/x') is False
    assert is_remediation_pull_request(pr_body='see nexa:remediation') is False
    assert is_remediation_pull_request() is False


def test_worker_claim_heartbeat_and_reap(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        headers = {'X-API-Key': 'test-key'}
        worker = client.post(f'{PREFIX}/workers/register', json={'pod_name': 'pod-a', 'worker_profile_id': 'profile-1', 'image_version': 'image-1'}, headers=headers)
        claimed = client.post(f'{PREFIX}/workers/worker-1/claim', headers=headers)
        heartbeat = client.post(f'{PREFIX}/workers/worker-1/heartbeat', json={'task_id': 'task-1'}, headers=headers)
        reaped = client.post(f'{PREFIX}/admin/review-queue/reap', headers=headers)
    assert worker.status_code == 200
    assert claimed.status_code == 200 and claimed.json()['status'] == 'running'
    assert heartbeat.status_code == 200
    assert reaped.status_code == 200 and reaped.json()['recovered'] == 1

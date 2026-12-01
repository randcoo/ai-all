from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.agent_runner.review_queue_router as queue_router
from app.db import schema as domain
from app.modules.agent_runner.review_queue import ReviewQueueService
from app.modules.settings.service import SettingsService


PREFIX = '/api/agent-runner/v1'

pytestmark = pytest.mark.usefixtures("enable_execution_gates")


def test_review_queue_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd0'
    user_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd1'
    enterprise_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd2'
    repository_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd3'
    credential_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd4'
    model_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd5'
    prompt_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd6'
    prompt_version_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd7'
    worker_profile_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2dd8'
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
        connection.execute(insert(domain.workspaces).values(id=workspace_id, slug='queue-api', name='Queue API', created_at=now, updated_at=now))
        connection.execute(insert(domain.users).values(id=user_id, email='queue-api@example.com', display_name='Queue API', created_at=now, updated_at=now))
        connection.execute(insert(domain.github_enterprise_instances).values(id=enterprise_id, host='queue-api.example.com', display_name='GHES', created_at=now, updated_at=now))
        connection.execute(insert(domain.repositories).values(
            id=repository_id, workspace_id=workspace_id, enterprise_instance_id=enterprise_id,
            github_repo_id=9002, owner='example', name='repository', full_name='example/repository',
            default_branch='main', access_mode='read_only', created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.provider_credentials).values(
            id=credential_id, user_id=user_id, provider_code='qoder', version=1,
            ciphertext=b'ciphertext', nonce=b'nonce', wrapped_dek=b'wrapped', kek_ref='local',
            kek_version='1', kek_material_id='material', aead='AES-256-GCM', format_version=1,
            dek_id=uuid4(), status='active', created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.model_profiles).values(
            id=model_id, workspace_id=workspace_id, provider_code='qoder', name='Default',
            model_id='qoder-model', parameters={}, created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.prompt_templates).values(
            id=prompt_id, workspace_id=workspace_id, key='review-default', name='Default',
            description='Review', created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.prompt_template_versions).values(
            id=prompt_version_id, template_id=prompt_id, version=1, status='published',
            manifest=manifest, checksum=checksum, created_at=now, published_at=now,
        ))
        connection.execute(insert(domain.worker_profiles).values(
            id=worker_profile_id, workspace_id=workspace_id, name='Reviewer',
            default_model_profile_id=model_id, default_prompt_version_id=prompt_version_id,
            created_at=now, updated_at=now,
        ))
    service = ReviewQueueService(engine)
    monkeypatch.setattr(main, 'API_KEY', 'test-key')
    monkeypatch.setattr(security, 'API_KEY', 'test-key')
    monkeypatch.setenv('BOOTSTRAP_USER_ID', user_id)
    monkeypatch.setattr(main, 'WORKER_ENABLED', False)
    monkeypatch.setattr(main, 'GITHUB_POLL_ENABLED', False)
    monkeypatch.setattr(main, 'init_db', lambda: None)
    monkeypatch.setattr(main, 'requeue_running_jobs', lambda: None)
    monkeypatch.setattr(main, 'recover_interrupted_publications', lambda: None)
    main.app.dependency_overrides[queue_router.get_review_queue_service] = lambda: service
    headers = {'X-API-Key': 'test-key'}
    try:
        with TestClient(main.app) as client:
            plan = client.post(f'{PREFIX}/workspaces/{workspace_id}/review-plans', json={'key': 'default', 'name': 'Default', 'description': 'Default'}, headers=headers)
            assert plan.status_code == 200
            item = client.post(f'{PREFIX}/review-plans/{plan.json()["id"]}/items', json={
                'role': 'correctness', 'required': True, 'order': 1,
                'worker_profile_id': worker_profile_id, 'model_profile_id': model_id,
                'prompt_version_id': prompt_version_id,
            }, headers={**headers, 'X-Workspace-ID': workspace_id})
            assert item.status_code == 200

            job = client.post(f'{PREFIX}/workspaces/{workspace_id}/review-jobs', json={
                'repository_id': repository_id, 'pr_number': 9, 'base_branch': 'main',
                'head_sha': 'b' * 40, 'plan_id': plan.json()['id'], 'diff': 'diff',
            }, headers=headers)
            assert job.status_code == 200
            job_id = job.json()['id']
            jobs = client.get(f'{PREFIX}/workspaces/{workspace_id}/review-jobs', headers=headers)
            assert jobs.status_code == 200
            assert jobs.json()['jobs'][0]['id'] == job_id
            assert jobs.json()['jobs'][0]['repository'] == 'example/repository'
            assert 'request_snapshot' not in jobs.json()['jobs'][0]
            detail = client.get(f'{PREFIX}/review-jobs/{job_id}', headers=headers)
            assert detail.status_code == 200
            assert detail.json()['repository'] == 'example/repository'
            assert detail.json()['finding_count'] == 0
            assert 'request_snapshot' not in detail.json()
            assert 'config_snapshot' not in detail.json()

            worker = client.post(f'{PREFIX}/workers/register', json={'pod_name': 'queue-api-pod', 'worker_profile_id': worker_profile_id, 'image_version': 'image-1'}, headers=headers)
            workers = client.get(f'{PREFIX}/admin/workers', headers=headers)
            assert workers.status_code == 200
            assert 'configured' not in workers.json()
            assert any(item['pod_name'] == 'queue-api-pod' for item in workers.json()['workers'])
            claimed = client.post(f'{PREFIX}/workers/{worker.json()["id"]}/claim', headers=headers)
            assert claimed.status_code == 200
            task_id = claimed.json()['id']

            heartbeat = client.post(f'{PREFIX}/workers/{worker.json()["id"]}/heartbeat', json={'task_id': task_id}, headers=headers)
            assert heartbeat.status_code == 200
            failed = client.post(f'{PREFIX}/tasks/{task_id}/fail', json={'error_class': 'permanent', 'error': 'invalid'}, headers={**headers, 'X-Worker-ID': worker.json()['id']})
            assert failed.status_code == 200 and failed.json()['status'] == 'failed'
            retried = client.post(f'{PREFIX}/tasks/{task_id}/retry', headers=headers)
            assert retried.status_code == 200 and retried.json()['auto_retry_remaining'] == 3

            settings = SettingsService(engine)
            flag = settings.resolve_flag('agent_runner.review.enabled', workspace_id, 'owner')
            settings.set_flag('workspace', workspace_id, 'agent_runner.review.enabled', False, 'api gate test', flag['etag'], 'owner')
            denied = client.post(f'{PREFIX}/workspaces/{workspace_id}/review-jobs', json={
                'repository_id': repository_id, 'pr_number': 10, 'base_branch': 'main',
                'head_sha': 'b' * 40, 'plan_id': plan.json()['id'], 'diff': 'diff',
            }, headers=headers)
            assert denied.status_code == 403
            assert denied.headers['content-type'].startswith('application/problem+json')
            assert denied.json()['code'] == 'feature_flag.review_disabled'
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

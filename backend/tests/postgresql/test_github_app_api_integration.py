import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.github_app.router as github_router
from app.db import schema as domain
from app.modules.github_app.service import GitHubAppService


PREFIX = '/api/integrations/v1/github'


class FakeClient:
    def issue_installation_token(self, host, app_config_id, installation_id, private_key_ref):
        return 'token', datetime.now(timezone.utc) + timedelta(minutes=10)

    def validate_pat(self, host, token_secret_ref):
        return True


class FakeResolver:
    def resolve(self, reference):
        return b'secret'


def test_github_app_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = '0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2db0'
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug='github-app-api', name='GitHub API',
        ))
    service = GitHubAppService(engine, FakeClient(), FakeResolver())
    monkeypatch.setattr(main, 'API_KEY', 'test-key')
    monkeypatch.setattr(security, 'API_KEY', 'test-key')
    monkeypatch.setattr(main, 'WORKER_ENABLED', False)
    monkeypatch.setattr(main, 'GITHUB_POLL_ENABLED', False)
    monkeypatch.setattr(main, 'init_db', lambda: None)
    monkeypatch.setattr(main, 'requeue_running_jobs', lambda: None)
    monkeypatch.setattr(main, 'recover_interrupted_publications', lambda: None)
    main.app.dependency_overrides[github_router.get_github_app_service] = lambda: service
    headers = {'X-API-Key': 'test-key'}
    try:
        with TestClient(main.app) as client:
            enterprise = client.post(f'{PREFIX}/enterprises', json={'host': 'github-api.enterprise.example', 'display_name': 'GHES'}, headers=headers)
            assert enterprise.status_code == 200
            enterprise_id = enterprise.json()['id']

            app = client.post(f'{PREFIX}/enterprises/{enterprise_id}/app-config', json={
                'client_id': 'client-id', 'private_key_ref': 'k8s://nexa/app-key',
                'webhook_secret_ref': 'k8s://nexa/webhook', 'permissions': {}, 'events': ['pull_request'],
            }, headers=headers)
            assert app.status_code == 200
            assert 'private_key' not in app.json()

            installation = client.post(f'{PREFIX}/app-configs/{app.json()["id"]}/installations', json={
                'github_installation_id': 7001, 'account_login': 'example', 'account_type': 'organization', 'permissions': {},
            }, headers={**headers, 'X-GitHub-Enterprise-ID': enterprise_id})
            assert installation.status_code == 200

            binding = client.post(f'{PREFIX}/workspaces/{workspace_id}/bindings', json={
                'installation_id': installation.json()['id'], 'is_primary': True,
            }, headers=headers)
            assert binding.status_code == 200

            repository = client.post(f'{PREFIX}/workspaces/{workspace_id}/repositories', json={
                'enterprise_id': enterprise_id, 'github_repo_id': 8001, 'owner': 'example',
                'name': 'repository', 'default_branch': 'main', 'access_mode': 'github_app',
                'installation_id': installation.json()['id'],
            }, headers=headers)
            assert repository.status_code == 200

            body = json.dumps({'installation': {'id': 7001}}, separators=(',', ':')).encode()
            signature = 'sha256=' + hmac.new(b'secret', body, hashlib.sha256).hexdigest()
            webhook = client.post(f'{PREFIX}/webhooks/{enterprise_id}', content=body, headers={
                'X-GitHub-Delivery': 'delivery-api-1', 'X-GitHub-Event': 'installation', 'X-Hub-Signature-256': signature,
            })
            assert webhook.status_code == 200
            assert webhook.json()['status'] == 'ignored'
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

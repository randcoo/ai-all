import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.github_app.router as github_router
from app.modules.github_app.errors import GitHubAppError


PREFIX = '/api/integrations/v1/github'


class FakeService:
    def create_enterprise(self, host, display_name, request_id=None):
        return {'id': 'enterprise-1', 'host': host, 'display_name': display_name}

    def create_app_config(self, enterprise_id, client_id, private_key_ref, webhook_secret_ref, permissions, events, request_id=None):
        return {'id': 'app-1', 'enterprise_id': enterprise_id, 'client_id': client_id, 'private_key_ref': private_key_ref, 'webhook_secret_ref': webhook_secret_ref}

    def create_installation(self, enterprise_id, app_config_id, github_installation_id, account_login, account_type, permissions, request_id=None):
        return {'id': 'installation-1', 'github_installation_id': github_installation_id}

    def bind_workspace(self, workspace_id, installation_id, is_primary, request_id=None):
        return {'workspace_id': workspace_id, 'installation_id': installation_id, 'is_primary': is_primary}

    def list_bindings(self, workspace_id):
        return []

    def create_service_account(self, workspace_id, enterprise_id, access_mode, token_secret_ref, created_by=None, request_id=None):
        return {'id': 'service-account-1', 'workspace_id': workspace_id, 'access_mode': access_mode}

    def register_repository(self, workspace_id, enterprise_id, github_repo_id, owner, name, default_branch, access_mode, installation_id=None, service_account_connection_id=None, request_id=None):
        return {'id': 'repository-1', 'full_name': f'{owner}/{name}', 'access_mode': access_mode}

    def accept_webhook(self, enterprise_id, body, signature, delivery_id, event_type, action):
        expected = 'sha256=' + hmac.new(b'secret', body, hashlib.sha256).hexdigest()
        if signature != expected:
            raise GitHubAppError(401, 'github_app.signature_invalid', 'Webhook signature is invalid')
        return {'delivery_id': delivery_id, 'status': 'processed', 'duplicate': False}


@pytest.fixture(autouse=True)
def clear_overrides():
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
    main.app.dependency_overrides[github_router.get_github_app_service] = lambda: FakeService()
    return TestClient(main.app)


def test_enterprise_requires_auth_and_returns_metadata(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        unauthorized = client.post(f'{PREFIX}/enterprises', json={'host': 'github.enterprise.example', 'display_name': 'GHES'})
        created = client.post(f'{PREFIX}/enterprises', json={'host': 'github.enterprise.example', 'display_name': 'GHES'}, headers={'X-API-Key': 'test-key'})
    assert unauthorized.status_code == 401
    assert created.status_code == 200
    assert created.json()['host'] == 'github.enterprise.example'


def test_webhook_verifies_signature_before_processing(monkeypatch) -> None:
    body = json.dumps({'installation': {'id': 1}}, separators=(',', ':')).encode()
    signature = 'sha256=' + hmac.new(b'secret', body, hashlib.sha256).hexdigest()
    headers = {'X-GitHub-Delivery': 'delivery-1', 'X-GitHub-Event': 'installation', 'X-Hub-Signature-256': signature}
    with _client(monkeypatch) as client:
        invalid = client.post(f'{PREFIX}/webhooks/enterprise-1', content=body, headers={**headers, 'X-Hub-Signature-256': 'sha256=bad'})
        valid = client.post(f'{PREFIX}/webhooks/enterprise-1', content=body, headers=headers)
    assert invalid.status_code == 401
    assert valid.status_code == 200
    assert valid.json()['status'] == 'processed'

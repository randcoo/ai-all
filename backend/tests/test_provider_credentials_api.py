import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.provider_credentials.router as credential_router
from app.modules.provider_credentials.errors import CredentialError


PREFIX = "/api/integrations/v1/provider-credentials"


class FakeCredentialService:
    def create(self, user_id, provider_code, secret, expires_at=None, request_id=None):
        return {"id": "credential-1", "user_id": user_id, "provider": provider_code, "version": 1, "status": "active", "masked_hint": "sk-...cret"}

    def rotate(self, user_id, provider_code, secret, expires_at=None, request_id=None):
        return {**self.create(user_id, provider_code, secret), "version": 2}

    def list(self, user_id, provider_code=None):
        return [self.create(user_id, provider_code or "qoder", "secret")]

    def get(self, credential_id, user_id):
        return {"id": credential_id, "user_id": user_id}

    def revoke(self, credential_id, user_id, request_id=None):
        return {"id": credential_id, "status": "revoked"}


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch, service=None):
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setenv("BOOTSTRAP_USER_ID", "bootstrap-user")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[credential_router.get_credential_service] = lambda: service or FakeCredentialService()
    return TestClient(main.app)


def test_create_requires_api_key(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(PREFIX, json={"provider": "qoder", "secret": "sk-test"})
    assert response.status_code == 401


def test_create_returns_metadata_only(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(
            PREFIX,
            json={"provider": "qoder", "secret": "sk-test", "user_id": "client-controlled"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 200
    body = response.json()
    assert body["masked_hint"] == "sk-...cret"
    assert "secret" not in body
    assert "ciphertext" not in body
    assert body["user_id"] != "client-controlled"


def test_rotate_list_get_and_revoke(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        headers = {"X-API-Key": "test-key"}
        rotated = client.post(f"{PREFIX}/rotate", json={"provider": "qoder", "secret": "sk-new"}, headers=headers)
        listed = client.get(PREFIX, params={"provider": "qoder"}, headers=headers)
        detail = client.get(f"{PREFIX}/credential-1", headers=headers)
        revoked = client.post(f"{PREFIX}/credential-1/revoke", headers=headers)
    assert rotated.status_code == 200 and rotated.json()["version"] == 2
    assert listed.status_code == 200 and listed.json()[0]["provider"] == "qoder"
    assert detail.status_code == 200
    assert revoked.status_code == 200 and revoked.json()["status"] == "revoked"


def test_missing_dependencies_return_problem_json(monkeypatch) -> None:
    def unavailable():
        raise CredentialError(503, "credential.kek_unavailable", "KEK is not configured")

    main.app.dependency_overrides[credential_router.get_credential_service] = unavailable
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setenv("BOOTSTRAP_USER_ID", "bootstrap-user")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    with TestClient(main.app) as client:
        response = client.get(PREFIX, headers={"X-API-Key": "test-key"})
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "credential.kek_unavailable"

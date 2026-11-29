import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.agent_runner.model_profile_router as profile_router
from app.modules.agent_runner.model_profiles import ModelProfileError


PREFIX = "/api/agent-runner/v1/workspaces/workspace-1/model-profiles"


class FakeService:
    def create(self, workspace_id, provider_code, name, model_id, parameters=None, is_default=False, request_id=None):
        return {"id": "profile-1", "workspace_id": workspace_id, "provider": provider_code, "name": name, "model_id": model_id, "is_default": is_default, "etag": '"etag-1"'}

    def list(self, workspace_id, provider_code=None):
        return [{"id": "profile-1", "etag": '"etag-1"'}]

    def get(self, profile_id, workspace_id):
        return {"id": profile_id, "etag": '"etag-1"'}

    def update(self, profile_id, workspace_id, if_match, **kwargs):
        if not if_match:
            raise ModelProfileError(428, "model_profile.precondition_required", "If-Match is required")
        return {"id": profile_id, "etag": '"etag-2"'}

    def set_default(self, profile_id, workspace_id, if_match, request_id=None):
        return self.update(profile_id, workspace_id, if_match)

    def delete(self, profile_id, workspace_id, if_match, request_id=None):
        return None

    def snapshot(self, profile_id, workspace_id):
        return {"model_profile_id": profile_id, "provider_code": "qoder", "model_id": "model-1", "parameters": {}}


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[profile_router.get_model_profile_service] = lambda: FakeService()
    return TestClient(main.app)


def test_create_requires_auth_and_returns_etag(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        unauthorized = client.post(PREFIX, json={"provider": "qoder", "name": "Fast", "model_id": "model-1"})
        created = client.post(
            PREFIX,
            json={"provider": "qoder", "name": "Fast", "model_id": "model-1", "is_default": True},
            headers={"X-API-Key": "test-key"},
        )
    assert unauthorized.status_code == 401
    assert created.status_code == 200
    assert created.headers["etag"] == '"etag-1"'


def test_missing_if_match_returns_problem_json(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.patch(
            f"{PREFIX}/profile-1",
            json={"name": "Renamed"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 428
    assert response.json()["code"] == "model_profile.precondition_required"


def test_list_default_delete_and_snapshot(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        headers = {"X-API-Key": "test-key"}
        listed = client.get(PREFIX, headers=headers)
        default = client.post(f"{PREFIX}/profile-1/default", headers={**headers, "If-Match": '"etag-1"'})
        snapshot = client.post(f"{PREFIX}/profile-1/snapshot", headers=headers)
        deleted = client.delete(f"{PREFIX}/profile-1", headers={**headers, "If-Match": '"etag-2"'})
    assert listed.status_code == 200
    assert default.status_code == 200 and default.headers["etag"] == '"etag-2"'
    assert snapshot.status_code == 200 and snapshot.json()["provider_code"] == "qoder"
    assert deleted.status_code == 204

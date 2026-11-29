import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.settings.router as settings_router
from app.modules.settings.errors import SettingsError


PREFIX = "/api/settings/v1"
KEY = "agent_runner.review.default_language"


class FakeSettingsService:
    def list_definitions(self):
        return {"settings": [{"key": KEY, "scope": "global"}], "feature_flags": []}

    def resolve_setting(self, key, workspace_id=None, actor_role="member"):
        return {
            "key": key,
            "effective_value": "en",
            "source": "default",
            "schema_version": 1,
            "is_override": False,
            "etag": '"default-etag"',
        }

    def update_setting(self, scope, workspace_id, key, value, if_match, actor_role, request_id=None):
        if not if_match:
            raise SettingsError(428, "settings.precondition_required", "If-Match is required")
        return {**self.resolve_setting(key, workspace_id), "effective_value": value, "etag": '"new-etag"'}

    def delete_setting(self, scope, workspace_id, key, if_match, actor_role, request_id=None):
        return self.resolve_setting(key, workspace_id)

    def list_flags(self, workspace_id=None):
        return []

    def resolve_flag(self, code, workspace_id=None, actor_role="member"):
        return {"code": code, "effective_value": False, "source": "default", "etag": '"flag-etag"'}

    def set_flag(self, scope, workspace_id, code, enabled, reason, if_match, actor_role, request_id=None):
        return {"code": code, "effective_value": enabled, "source": scope, "etag": '"flag-new-etag"'}

    def snapshot(self, workspace_id, keys=None, flag_codes=None, actor_role="member"):
        return {"workspace_id": workspace_id, "settings": [], "feature_flags": []}


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch, service=None):
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    selected = service or FakeSettingsService()
    main.app.dependency_overrides[settings_router.get_settings_service] = lambda: selected
    return TestClient(main.app)


def test_definitions_require_api_key(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.get(f"{PREFIX}/definitions")
    assert response.status_code == 401


def test_definitions_and_effective_return_etag(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        definitions = client.get(f"{PREFIX}/definitions", headers={"X-API-Key": "test-key"})
        effective = client.get(
            f"{PREFIX}/effective",
            params={"key": KEY},
            headers={"X-API-Key": "test-key"},
        )
    assert definitions.status_code == 200
    assert definitions.json()["settings"][0]["key"] == KEY
    assert effective.status_code == 200
    assert effective.headers["etag"] == '"default-etag"'
    assert effective.json()["source"] == "default"


def test_patch_missing_if_match_returns_problem_json(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.patch(
            f"{PREFIX}/global/{KEY}",
            json={"value": "zh"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 428
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "settings.precondition_required"


def test_patch_with_if_match_returns_new_etag(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.patch(
            f"{PREFIX}/global/{KEY}",
            json={"value": "zh"},
            headers={"X-API-Key": "test-key", "If-Match": '"default-etag"'},
        )
    assert response.status_code == 200
    assert response.headers["etag"] == '"new-etag"'
    assert response.json()["effective_value"] == "zh"


def test_missing_database_returns_settings_unavailable(monkeypatch) -> None:
    def unavailable():
        raise SettingsError(503, "settings.unavailable", "DATABASE_URL is not configured")

    main.app.dependency_overrides[settings_router.get_settings_service] = unavailable
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    with TestClient(main.app) as client:
        response = client.get(f"{PREFIX}/definitions", headers={"X-API-Key": "test-key"})
    assert response.status_code == 503
    assert response.json()["code"] == "settings.unavailable"

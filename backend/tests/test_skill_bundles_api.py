import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.agent_runner.skill_bundle_router as skill_router
from app.modules.agent_runner.skill_bundles import SkillBundleError


PREFIX = "/api/agent-runner/v1/workspaces/workspace-1/skill-bundles"


class FakeService:
    def create(self, workspace_id, key, name, description, source_uri, manifest, request_id=None, *, source_type="local", source_ref=None):
        self.last_create = {"source_type": source_type, "source_ref": source_ref, "source_uri": source_uri}
        return {"id": "bundle-1", "key": key, "etag": '"bundle-etag"'}

    def list(self, workspace_id):
        return [{"id": "bundle-1", "etag": '"bundle-etag"'}]

    def get(self, bundle_id, workspace_id):
        return {"id": bundle_id, "etag": '"bundle-etag"'}

    def list_versions(self, bundle_id, workspace_id):
        return [{"id": "version-1", "status": "draft", "etag": '"version-etag"'}]

    def create_draft(self, bundle_id, workspace_id, source_uri, manifest, if_match, request_id=None, *, source_type="local", source_ref=None):
        return {"id": "version-2", "status": "draft", "etag": '"version-etag-2"'}

    def update_draft(self, version_id, workspace_id, manifest, if_match, request_id=None):
        return {"id": version_id, "status": "draft", "etag": '"version-etag-2"'}

    def publish(self, version_id, workspace_id, if_match, request_id=None):
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        return {"id": version_id, "status": "published", "etag": '"published-etag"'}

    def archive(self, version_id, workspace_id, if_match, request_id=None):
        return {"id": version_id, "status": "archived", "etag": '"archived-etag"'}

    def delete(self, bundle_id, workspace_id, if_match, request_id=None):
        return None

    def snapshot(self, version_id, workspace_id, provider_code):
        return {"skill_version_id": version_id, "selected_provider_adaptation": {"provider": provider_code}}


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
    main.app.dependency_overrides[skill_router.get_skill_bundle_service] = lambda: FakeService()
    return TestClient(main.app)


def _manifest():
    return {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review", "version": 1,
        "status": "draft", "skills": [{"name": "review", "entry": "SKILL.md", "invocation": "automatic"}],
        "tools": {"mode": "allowlist", "allow": ["Read"]},
        "mcp_servers": {"mode": "allowlist", "allow": []},
        "provider_adaptations": {"qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"}},
        "compatibility": {"providers": ["qoder"], "required_capabilities": ["structured_output"], "forbidden_capabilities": ["write"]},
    }


def test_create_requires_auth_and_returns_etag(monkeypatch) -> None:
    payload = {"key": "read-only-review", "name": "Review", "description": "Review", "source_uri": "/data/skills/review", "manifest": _manifest()}
    with _client(monkeypatch) as client:
        unauthorized = client.post(PREFIX, json=payload)
        created = client.post(PREFIX, json=payload, headers={"X-API-Key": "test-key"})
    assert unauthorized.status_code == 401
    assert created.status_code == 200
    assert created.headers["etag"] == '"bundle-etag"'


def test_create_forwards_git_source_contract(monkeypatch) -> None:
    service = FakeService()
    with _client(monkeypatch) as client:
        main.app.dependency_overrides[skill_router.get_skill_bundle_service] = lambda: service
        response = client.post(
            PREFIX,
            json={
                "key": "read-only-review", "name": "Review", "description": "Review",
                "source_uri": "https://github.com/example/skills.git",
                "source_type": "git", "source_ref": "a" * 40,
                "manifest": _manifest(),
            },
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 200
    assert service.last_create == {
        "source_type": "git",
        "source_ref": "a" * 40,
        "source_uri": "https://github.com/example/skills.git",
    }


def test_publish_missing_if_match_returns_problem(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(f"{PREFIX}/versions/version-1/publish", headers={"X-API-Key": "test-key"})
    assert response.status_code == 428
    assert response.json()["code"] == "skill_bundle.precondition_required"


def test_snapshot_archive_and_delete(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        headers = {"X-API-Key": "test-key"}
        snapshot = client.post(f"{PREFIX}/versions/version-1/snapshot", json={"provider": "qoder"}, headers=headers)
        archived = client.post(f"{PREFIX}/versions/version-1/archive", headers={**headers, "If-Match": '"published-etag"'})
        deleted = client.delete(f"{PREFIX}/bundle-1", headers={**headers, "If-Match": '"bundle-etag"'})
    assert snapshot.status_code == 200
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    assert deleted.status_code == 204

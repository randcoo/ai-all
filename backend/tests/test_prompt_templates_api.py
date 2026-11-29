import pytest
from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.agent_runner.prompt_template_router as prompt_router
from app.modules.agent_runner.prompt_templates import PromptTemplateError


PREFIX = "/api/agent-runner/v1/workspaces/workspace-1/prompt-templates"


class FakeService:
    def create(self, workspace_id, key, name, description, manifest, request_id=None):
        return {"id": "template-1", "key": key, "etag": '"template-etag"'}

    def list(self, workspace_id):
        return [{"id": "template-1", "etag": '"template-etag"'}]

    def get(self, template_id, workspace_id):
        return {"id": template_id, "etag": '"template-etag"'}

    def list_versions(self, template_id, workspace_id):
        return [{"id": "version-1", "status": "draft", "etag": '"version-etag"'}]

    def create_draft(self, template_id, workspace_id, manifest, if_match, request_id=None):
        return {"id": "version-2", "status": "draft", "etag": '"version-etag-2"'}

    def update_draft(self, version_id, workspace_id, manifest, if_match, request_id=None):
        return {"id": version_id, "status": "draft", "etag": '"version-etag-2"'}

    def publish(self, version_id, workspace_id, if_match, request_id=None):
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        return {"id": version_id, "status": "published", "etag": '"published-etag"'}

    def archive(self, version_id, workspace_id, if_match, request_id=None):
        return {"id": version_id, "status": "archived", "etag": '"archived-etag"'}

    def delete(self, template_id, workspace_id, if_match, request_id=None):
        return None

    def snapshot(self, version_id, workspace_id, variables):
        return {"prompt_version_id": version_id, "version": 1, "checksum": "sha256:" + "a" * 64}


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
    main.app.dependency_overrides[prompt_router.get_prompt_template_service] = lambda: FakeService()
    return TestClient(main.app)


def _manifest():
    return {
        "kind": "PromptTemplate", "schema_version": 1, "key": "review-default", "version": 1,
        "status": "draft", "variables": {}, "content": "Review the diff.",
    }


def test_create_requires_auth_and_returns_etag(monkeypatch) -> None:
    payload = {"key": "review-default", "name": "Default", "description": "Review", "manifest": _manifest()}
    with _client(monkeypatch) as client:
        unauthorized = client.post(PREFIX, json=payload)
        created = client.post(PREFIX, json=payload, headers={"X-API-Key": "test-key"})
    assert unauthorized.status_code == 401
    assert created.status_code == 200
    assert created.headers["etag"] == '"template-etag"'


def test_publish_missing_if_match_returns_problem(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(
            f"{PREFIX}/versions/version-1/publish",
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 428
    assert response.json()["code"] == "prompt_template.precondition_required"


def test_versions_snapshot_archive_and_delete(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        headers = {"X-API-Key": "test-key"}
        versions = client.get(f"{PREFIX}/template-1/versions", headers=headers)
        snapshot = client.post(f"{PREFIX}/versions/version-1/snapshot", json={"variables": {}}, headers=headers)
        archived = client.post(f"{PREFIX}/versions/version-1/archive", headers={**headers, "If-Match": '"published-etag"'})
        deleted = client.delete(f"{PREFIX}/template-1", headers={**headers, "If-Match": '"template-etag"'})
    assert versions.status_code == 200
    assert snapshot.status_code == 200 and snapshot.json()["version"] == 1
    assert archived.status_code == 200 and archived.json()["status"] == "archived"
    assert deleted.status_code == 204

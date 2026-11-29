from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.agent_runner.prompt_template_router as prompt_router
from app.db import schema as domain
from app.modules.agent_runner.prompt_templates import PromptTemplateService


PREFIX = "/api/agent-runner/v1/workspaces/{workspace}/prompt-templates"


def _manifest(content: str, version: int = 1, status: str = "draft") -> dict:
    return {
        "kind": "PromptTemplate", "schema_version": 1, "key": "review-default",
        "version": version, "status": status,
        "variables": {"repository": {"type": "string", "required": True}},
        "content": content,
    }


def test_prompt_template_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d80"
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug="prompt-template-api", name="Prompt API",
        ))
    service = PromptTemplateService(engine)
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[prompt_router.get_prompt_template_service] = lambda: service
    headers = {"X-API-Key": "test-key"}
    url = PREFIX.format(workspace=workspace_id)
    try:
        with TestClient(main.app) as client:
            created = client.post(url, json={
                "key": "review-default", "name": "Default", "description": "Review",
                "manifest": _manifest("Review {{repository}}."),
            }, headers=headers)
            assert created.status_code == 200
            template_id = created.json()["id"]

            versions = client.get(f"{url}/{template_id}/versions", headers=headers).json()
            published = client.post(
                f"{url}/versions/{versions[0]['id']}/publish",
                headers={**headers, "If-Match": versions[0]["etag"]},
            )
            assert published.status_code == 200
            assert published.json()["status"] == "published"

            snapshot = client.post(
                f"{url}/versions/{versions[0]['id']}/snapshot",
                json={"variables": {"repository": "owner/repo"}}, headers=headers,
            )
            assert snapshot.status_code == 200
            assert snapshot.json()["resolved_variables"]["repository"] == "owner/repo"

            second = client.post(
                f"{url}/{template_id}/versions",
                json={"manifest": _manifest("Review {{repository}} carefully.", 2)},
                headers={**headers, "If-Match": created.headers["etag"]},
            )
            assert second.status_code == 200
            second_published = client.post(
                f"{url}/versions/{second.json()['id']}/publish",
                headers={**headers, "If-Match": second.headers["etag"]},
            )
            assert second_published.status_code == 200

            current = client.get(f"{url}/{template_id}", headers=headers)
            deleted = client.delete(f"{url}/{template_id}", headers={**headers, "If-Match": current.headers["etag"]})
            assert deleted.status_code == 204
            assert client.get(f"{url}/{template_id}", headers=headers).status_code == 404
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

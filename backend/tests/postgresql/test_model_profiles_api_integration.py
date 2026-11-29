from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.agent_runner.model_profile_router as profile_router
from app.db import schema as domain
from app.modules.agent_runner.model_profiles import ModelProfileService


PREFIX = "/api/agent-runner/v1/workspaces/{workspace}/model-profiles"


def test_model_profile_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d70"
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug="model-profile-api", name="Model Profile API",
        ))
    service = ModelProfileService(engine)
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[profile_router.get_model_profile_service] = lambda: service
    headers = {"X-API-Key": "test-key"}
    url = PREFIX.format(workspace=workspace_id)
    try:
        with TestClient(main.app) as client:
            created = client.post(url, json={
                "provider": "qoder", "name": "Fast", "model_id": "qoder-fast",
                "parameters": {"temperature": 0.1}, "is_default": True,
            }, headers=headers)
            assert created.status_code == 200
            profile_id = created.json()["id"]

            second = client.post(url, json={
                "provider": "qoder", "name": "Deep", "model_id": "qoder-deep",
                "parameters": {"reasoning_effort": "high"},
            }, headers=headers)
            assert second.status_code == 200

            default = client.post(f"{url}/{second.json()['id']}/default", headers={**headers, "If-Match": second.headers["etag"]})
            assert default.status_code == 200
            assert default.json()["is_default"] is True

            current = client.get(f"{url}/{profile_id}", headers=headers)
            updated = client.patch(f"{url}/{profile_id}", json={"name": "Renamed"}, headers={**headers, "If-Match": current.headers["etag"]})
            assert updated.status_code == 200
            assert updated.json()["name"] == "Renamed"

            snapshot = client.post(f"{url}/{profile_id}/snapshot", headers=headers)
            assert snapshot.status_code == 200
            assert snapshot.json()["provider_code"] == "qoder"
            assert "credential_id" not in snapshot.json()

            deleted = client.delete(f"{url}/{profile_id}", headers={**headers, "If-Match": updated.headers["etag"]})
            assert deleted.status_code == 204
            assert client.get(f"{url}/{profile_id}", headers=headers).status_code == 404
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.settings.router as settings_router
from app.db import schema as domain
from app.modules.settings.service import SettingsService


PREFIX = "/api/settings/v1"
KEY = "agent_runner.review.default_language"
FLAG = "agent_runner.review.enabled"


def test_settings_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = SettingsService(engine)
    workspace_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40"
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug="api-settings", name="API Settings",
        ))

    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[settings_router.get_settings_service] = lambda: service
    headers = {"X-API-Key": "test-key"}
    try:
        with TestClient(main.app) as client:
            definitions = client.get(f"{PREFIX}/definitions", headers=headers)
            assert definitions.status_code == 200
            assert len(definitions.json()["settings"]) == 14

            effective = client.get(f"{PREFIX}/effective", params={"key": KEY}, headers=headers)
            assert effective.status_code == 200
            assert effective.headers["etag"]

            global_update = client.patch(
                f"{PREFIX}/global/{KEY}",
                json={"value": "zh"},
                headers={**headers, "If-Match": effective.headers["etag"]},
            )
            assert global_update.status_code == 200
            assert global_update.json()["effective_value"] == "zh"

            workspace_effective = client.get(
                f"{PREFIX}/effective",
                params={"key": KEY, "workspace_id": workspace_id},
                headers=headers,
            )
            workspace_update = client.patch(
                f"{PREFIX}/workspaces/{workspace_id}/{KEY}",
                json={"value": "ko"},
                headers={**headers, "If-Match": workspace_effective.headers["etag"]},
            )
            assert workspace_update.status_code == 200
            assert workspace_update.json()["effective_value"] == "ko"

            stale = client.patch(
                f"{PREFIX}/global/{KEY}",
                json={"value": "en"},
                headers={**headers, "If-Match": effective.headers["etag"]},
            )
            assert stale.status_code == 409
            assert stale.json()["code"] == "settings.version_conflict"

            flag = client.get(f"{PREFIX}/feature-flags", headers=headers).json()["feature_flags"][0]
            flag_update = client.patch(
                f"{PREFIX}/feature-flags/{FLAG}",
                json={"scope": "global", "enabled": True, "reason": "integration test"},
                headers={**headers, "If-Match": flag["etag"]},
            )
            assert flag_update.status_code == 200
            assert flag_update.json()["effective_value"] is True

            snapshot = client.post(
                f"{PREFIX}/snapshots",
                json={"workspace_id": workspace_id, "keys": [KEY], "flag_codes": [FLAG]},
                headers=headers,
            )
            assert snapshot.status_code == 200
            assert snapshot.json()["settings"][0]["effective_value"] == "ko"
            assert snapshot.json()["feature_flags"][0]["effective_value"] is True
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

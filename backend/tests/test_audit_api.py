from datetime import datetime, timezone
from unittest.mock import Mock
from uuid import UUID

from fastapi.testclient import TestClient
import pytest

import app.main as main
import app.core.security as security
from app.modules.audit.errors import AuditError
from app.modules.audit.router import get_audit_service


@pytest.fixture
def audit_client(monkeypatch):
    service = Mock()
    service.list.return_value = {"items": [], "next_cursor": None, "filters": {}, "limit": 100}
    service.create_export.return_value = {
        "id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40",
        "status": "completed",
        "row_count": 0,
    }
    service.get_export.return_value = {"id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40", "status": "completed"}
    service.download_export.return_value = "id,action\nevent-1,settings.updated\n"
    service.purge.return_value = {"batches": []}
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[get_audit_service] = lambda: service
    try:
        with TestClient(main.app) as client:
            yield client, service
    finally:
        main.app.dependency_overrides.pop(get_audit_service, None)


def test_audit_list_requires_owner_api_key(audit_client) -> None:
    client, service = audit_client
    response = client.get("/api/platform/v1/audit-events")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "audit.unauthorized"
    service.list.assert_not_called()


def test_audit_list_parses_filters_and_cursor(audit_client) -> None:
    client, service = audit_client
    workspace_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40"
    response = client.get(
        "/api/platform/v1/audit-events",
        params={
            "workspace_id": workspace_id,
            "action": "settings.updated",
            "security_class": "standard",
            "created_from": "2026-11-01T00:00:00Z",
            "cursor": "opaque",
            "limit": "25",
        },
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 200
    service.list.assert_called_once()
    kwargs = service.list.call_args.kwargs
    assert kwargs["workspace_id"] == UUID(workspace_id)
    assert kwargs["created_from"] == datetime(2026, 11, 1, tzinfo=timezone.utc)
    assert kwargs["cursor"] == "opaque"
    assert kwargs["limit"] == 25


def test_audit_invalid_cursor_returns_problem_json(audit_client) -> None:
    client, service = audit_client
    service.list.side_effect = AuditError(400, "audit.cursor_invalid", "Audit cursor is invalid")
    response = client.get(
        "/api/platform/v1/audit-events",
        params={"cursor": "bad"},
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "audit.cursor_invalid"


def test_audit_export_returns_202_and_download_csv(audit_client) -> None:
    client, service = audit_client
    response = client.post(
        "/api/platform/v1/audit-events/exports",
        json={"action": "settings.updated", "limit": "5000"},
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 202
    assert response.json()["status"] == "completed"
    download = client.get(
        "/api/platform/v1/audit-events/exports/0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40/download",
        headers={"X-API-Key": "test-key"},
    )
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    assert "settings.updated" in download.text


def test_audit_purge_returns_503_without_retention(audit_client) -> None:
    client, service = audit_client
    service.purge.side_effect = AuditError(503, "audit.retention_unavailable", "RETENTION_DATABASE_URL is not configured")
    response = client.post(
        "/api/platform/v1/audit-events/purge",
        json={"batch_size": "1000"},
        headers={"X-API-Key": "test-key"},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "audit.retention_unavailable"

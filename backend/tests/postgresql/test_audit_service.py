from datetime import datetime, timedelta, timezone
import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, delete, insert, text
from sqlalchemy.engine import make_url

from app.db import schema as domain
from app.modules.audit.errors import AuditError
from app.modules.audit.service import AuditService


@pytest.fixture(autouse=True)
def clean_audit_state(migrated_database):
    engine = create_engine(migrated_database)
    retention_url = make_url(os.environ["NEXA_TEST_POSTGRES_RETENTION_URL"]).set(
        database=make_url(migrated_database).database,
    )
    retention_engine = create_engine(retention_url)
    with engine.begin() as connection:
        connection.execute(delete(domain.audit_exports))
    with retention_engine.begin() as connection:
        connection.execute(delete(domain.audit_events))
    yield
    with engine.begin() as connection:
        connection.execute(delete(domain.audit_exports))
    with retention_engine.begin() as connection:
        connection.execute(delete(domain.audit_events))
    retention_engine.dispose()
    engine.dispose()


def _event(action: str, created_at: datetime, *, security_class: str = "standard", workspace_id=None, metadata=None):
    return {
        "id": uuid4(),
        "workspace_id": workspace_id,
        "actor_type": "service",
        "actor_user_id": None,
        "auth_method": "api_key",
        "request_id": str(uuid4()),
        "action": action,
        "target_type": "setting",
        "target_id": "agent_runner.review.enabled",
        "before": None,
        "after": {"enabled": True},
        "metadata": metadata or {},
        "security_class": security_class,
        "created_at": created_at,
    }


def test_query_cursor_filters_and_redaction(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = AuditService(engine)
    now = datetime.now(timezone.utc)
    workspace_id = uuid4()
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"audit-{workspace_id}", name="Audit",
        ))
        connection.execute(insert(domain.audit_events), [
            _event("settings.updated", now - timedelta(minutes=3), workspace_id=workspace_id),
            _event("settings.updated", now - timedelta(minutes=2), workspace_id=workspace_id, metadata={
                "api_key": "should-drop",
                "note": "ghp_1234567890abcdefghijklmnopqrstuvwxyz",
            }),
            _event("finding.approved", now - timedelta(minutes=1), security_class="security"),
        ])

    first = service.list(workspace_id=workspace_id, action="settings.updated", limit=1)
    assert len(first["items"]) == 1
    assert first["items"][0]["action"] == "settings.updated"
    assert first["next_cursor"]
    second = service.list(workspace_id=workspace_id, action="settings.updated", limit=1, cursor=first["next_cursor"])
    assert len(second["items"]) == 1
    assert second["items"][0]["id"] != first["items"][0]["id"]
    assert second["next_cursor"] is None

    detail = service.get(first["items"][0]["id"])
    assert detail["metadata"] == {"note": "[REDACTED]"}
    security = service.list(security_class="security", created_from=now - timedelta(hours=1))
    assert [item["action"] for item in security["items"]] == ["finding.approved"]
    engine.dispose()


def test_cursor_orders_equal_timestamps_by_uuid(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = AuditService(engine)
    created_at = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    low_id = UUID("0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40")
    high_id = UUID("0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d41")
    first_event = _event("settings.updated", created_at)
    second_event = _event("settings.updated", created_at)
    first_event["id"] = low_id
    second_event["id"] = high_id
    with engine.begin() as connection:
        connection.execute(insert(domain.audit_events), [first_event, second_event])

    first = service.list(limit=1)
    second = service.list(limit=1, cursor=first["next_cursor"])

    assert first["items"][0]["id"] == high_id
    assert second["items"][0]["id"] == low_id
    assert second["next_cursor"] is None
    engine.dispose()


def test_export_is_bounded_durable_and_downloadable(migrated_database) -> None:
    engine = create_engine(migrated_database)
    runtime_url = make_url(os.environ["NEXA_TEST_POSTGRES_RUNTIME_URL"]).set(
        database=make_url(migrated_database).database,
    )
    runtime_engine = create_engine(runtime_url)
    service = AuditService(runtime_engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(insert(domain.audit_events), [
            _event("settings.updated", now - timedelta(minutes=2)),
            _event("settings.updated", now - timedelta(minutes=1)),
            _event("finding.approved", now, security_class="security"),
        ])

    export = service.create_export(action="settings.updated", limit=5000)
    assert export["status"] == "completed"
    assert export["row_count"] == 2
    assert "content" not in export
    metadata = service.get_export(export["id"])
    assert metadata["row_count"] == 2
    content = service.download_export(export["id"])
    assert content.count("settings.updated") == 2
    assert "finding.approved" not in content
    runtime_engine.dispose()
    engine.dispose()


def test_purge_respects_class_retention_and_writes_cleanup_evidence(migrated_database) -> None:
    engine = create_engine(migrated_database)
    retention_url = make_url(os.environ["NEXA_TEST_POSTGRES_RETENTION_URL"]).set(
        database=make_url(migrated_database).database,
    )
    retention_engine = create_engine(retention_url)
    service = AuditService(engine, retention_engine=retention_engine)
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(insert(domain.audit_events), [
            _event("settings.updated", now - timedelta(days=100)),
            _event("credential.revoked", now - timedelta(days=400), security_class="security"),
            _event("settings.updated", now - timedelta(days=10)),
            _event("finding.published", now - timedelta(days=10), security_class="security"),
        ])

    result = service.purge(batch_size=10)

    assert {item["security_class"]: item["deleted_count"] for item in result["batches"]} == {
        "standard": 1,
        "security": 1,
    }
    with engine.connect() as connection:
        remaining = connection.execute(text(
            "SELECT action FROM platform.audit_events WHERE action <> 'audit.purged' ORDER BY action"
        )).scalars().all()
        cleanup = connection.execute(text(
            "SELECT metadata FROM platform.audit_events WHERE action = 'audit.purged'"
        )).mappings().all()
    assert sorted(remaining) == ["finding.published", "settings.updated"]
    assert len(cleanup) == 2
    assert all(item["metadata"]["deleted_count"] == 1 for item in cleanup)
    retention_engine.dispose()
    engine.dispose()


def test_export_and_purge_caps_are_enforced(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = AuditService(engine)
    with pytest.raises(AuditError) as export_error:
        service.create_export(limit=5001)
    with pytest.raises(AuditError) as purge_error:
        service.purge(batch_size=5001)
    assert export_error.value.status == 400
    assert purge_error.value.status == 400
    engine.dispose()


def test_purge_requires_retention_storage(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = AuditService(engine)
    with pytest.raises(Exception) as caught:
        service.purge(batch_size=10)
    assert getattr(caught.value, "status", None) == 503
    engine.dispose()

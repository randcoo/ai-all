from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, delete, insert, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.audit.contracts import audit_csv, decode_cursor, encode_cursor, redact_audit_metadata, redact_audit_value
from app.modules.audit.errors import AuditError
from app.modules.settings.service import SettingsService


class AuditService:
    def __init__(self, runtime_engine: Engine, retention_engine: Engine | None = None) -> None:
        self.runtime_engine = runtime_engine
        self.retention_engine = retention_engine

    def _statement(
        self,
        *,
        workspace_id: UUID | None,
        actor_user_id: UUID | None,
        action: str | None,
        target_type: str | None,
        target_id: str | None,
        security_class: str | None,
        created_from: datetime | None,
        created_to: datetime | None,
        cursor: str | None,
    ):
        if security_class not in (None, "standard", "security"):
            raise AuditError(400, "audit.filter_invalid", "security_class must be standard or security")
        if created_from and created_to and created_from > created_to:
            raise AuditError(400, "audit.filter_invalid", "created_from must not be after created_to")
        statement = select(domain.audit_events)
        conditions = []
        if workspace_id:
            conditions.append(domain.audit_events.c.workspace_id == workspace_id)
        if actor_user_id:
            conditions.append(domain.audit_events.c.actor_user_id == actor_user_id)
        if action:
            conditions.append(domain.audit_events.c.action == action)
        if target_type:
            conditions.append(domain.audit_events.c.target_type == target_type)
        if target_id:
            conditions.append(domain.audit_events.c.target_id == target_id)
        if security_class:
            conditions.append(domain.audit_events.c.security_class == security_class)
        if created_from:
            conditions.append(domain.audit_events.c.created_at >= created_from)
        if created_to:
            conditions.append(domain.audit_events.c.created_at <= created_to)
        if cursor:
            cursor_time, cursor_id = decode_cursor(cursor)
            conditions.append(or_(
                domain.audit_events.c.created_at < cursor_time,
                and_(
                    domain.audit_events.c.created_at == cursor_time,
                    domain.audit_events.c.id < cursor_id,
                ),
            ))
        return statement.where(*conditions).order_by(
            domain.audit_events.c.created_at.desc(),
            domain.audit_events.c.id.desc(),
        )

    @staticmethod
    def _serialize_event(row) -> dict[str, Any]:
        event = dict(row)
        for field in ("source_ip", "user_agent", "auth_method", "request_id", "action", "target_type", "target_id"):
            event[field] = redact_audit_value(event.get(field))
        for field in ("before", "after"):
            event[field] = redact_audit_value(event.get(field))
        event["metadata"] = redact_audit_metadata(event.get("metadata"))
        return event

    def list(
        self,
        *,
        workspace_id: UUID | None = None,
        actor_user_id: UUID | None = None,
        action: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        security_class: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        cursor: str | None = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        if limit < 1 or limit > 500:
            raise AuditError(400, "audit.filter_invalid", "limit must be between 1 and 500")
        statement = self._statement(
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            security_class=security_class,
            created_from=created_from,
            created_to=created_to,
            cursor=cursor,
        ).limit(limit + 1)
        try:
            with self.runtime_engine.connect() as connection:
                rows = connection.execute(statement).mappings().all()
        except SQLAlchemyError as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit storage is unavailable") from exc
        has_more = len(rows) > limit
        visible = rows[:limit]
        next_cursor = encode_cursor(visible[-1]["created_at"], visible[-1]["id"]) if has_more else None
        return {
            "items": [self._serialize_event(row) for row in visible],
            "next_cursor": next_cursor,
            "filters": {
                "workspace_id": str(workspace_id) if workspace_id else None,
                "actor_user_id": str(actor_user_id) if actor_user_id else None,
                "action": action,
                "target_type": target_type,
                "target_id": target_id,
                "security_class": security_class,
                "created_from": created_from.isoformat() if created_from else None,
                "created_to": created_to.isoformat() if created_to else None,
            },
            "limit": limit,
        }

    def get(self, event_id: UUID) -> dict[str, Any]:
        try:
            with self.runtime_engine.connect() as connection:
                row = connection.execute(
                    select(domain.audit_events).where(domain.audit_events.c.id == event_id)
                ).mappings().first()
        except SQLAlchemyError as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit storage is unavailable") from exc
        if row is None:
            raise AuditError(404, "audit.event_not_found", "Audit Event not found")
        return self._serialize_event(row)

    def create_export(
        self,
        *,
        requested_by: UUID | None = None,
        limit: int = 5000,
        **filters,
    ) -> dict[str, Any]:
        if limit < 1 or limit > 5000:
            raise AuditError(400, "audit.filter_invalid", "Export limit must be between 1 and 5000")
        cursor = filters.pop("cursor", None)
        events = []
        applied_filters = None
        while len(events) < limit:
            page = self.list(limit=min(500, limit - len(events)), cursor=cursor, **filters)
            events.extend(page["items"])
            applied_filters = page["filters"]
            cursor = page["next_cursor"]
            if not cursor:
                break
        rows = []
        for event in events:
            rows.append({
                "id": str(event["id"]),
                "created_at": event["created_at"].isoformat(),
                "workspace_id": str(event["workspace_id"]) if event["workspace_id"] else None,
                "actor_type": event["actor_type"],
                "actor_user_id": str(event["actor_user_id"]) if event["actor_user_id"] else None,
                "auth_method": event["auth_method"],
                "request_id": event["request_id"],
                "action": event["action"],
                "target_type": event["target_type"],
                "target_id": event["target_id"],
                "before": event["before"],
                "after": event["after"],
                "metadata": event["metadata"],
                "security_class": event["security_class"],
            })
        export_id = uuid4()
        now = datetime.now(timezone.utc)
        try:
            with self.runtime_engine.begin() as connection:
                connection.execute(insert(domain.audit_exports).values(
                    id=export_id,
                    workspace_id=filters.get("workspace_id"),
                    requested_by=requested_by,
                    status="completed",
                    filters=applied_filters,
                    row_count=len(rows),
                    content=audit_csv(rows),
                    created_at=now,
                    completed_at=now,
                ))
        except SQLAlchemyError as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit export could not be stored") from exc
        return self.get_export(export_id)

    def get_export(self, export_id: UUID) -> dict[str, Any]:
        try:
            with self.runtime_engine.connect() as connection:
                row = connection.execute(
                    select(domain.audit_exports).where(domain.audit_exports.c.id == export_id)
                ).mappings().first()
        except SQLAlchemyError as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit export storage is unavailable") from exc
        if row is None:
            raise AuditError(404, "audit.export_not_found", "Audit export not found")
        export = dict(row)
        export.pop("content", None)
        return export

    def download_export(self, export_id: UUID) -> str:
        try:
            with self.runtime_engine.connect() as connection:
                row = connection.execute(
                    select(domain.audit_exports.c.status, domain.audit_exports.c.content)
                    .where(domain.audit_exports.c.id == export_id)
                ).mappings().first()
        except SQLAlchemyError as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit export storage is unavailable") from exc
        if row is None:
            raise AuditError(404, "audit.export_not_found", "Audit export not found")
        if row["status"] != "completed" or row["content"] is None:
            raise AuditError(409, "audit.export_not_ready", "Audit export is not ready")
        return row["content"]

    def purge(self, *, batch_size: int = 1000) -> dict[str, Any]:
        if batch_size < 1 or batch_size > 5000:
            raise AuditError(400, "audit.filter_invalid", "batch_size must be between 1 and 5000")
        if self.retention_engine is None:
            raise AuditError(503, "audit.retention_unavailable", "RETENTION_DATABASE_URL is not configured")
        try:
            standard_days = SettingsService(self.runtime_engine).resolve_setting(
                "platform.audit.retention_days", None, "member",
            )["effective_value"]
        except Exception as exc:
            raise AuditError(503, "audit.storage_unavailable", "Audit retention Setting is unavailable") from exc
        now = datetime.now(timezone.utc)
        batches = []
        for security_class, days in (("standard", standard_days), ("security", 365)):
            cutoff = now - timedelta(days=days)
            selected = select(domain.audit_events.c.id).where(
                domain.audit_events.c.security_class == security_class,
                domain.audit_events.c.created_at < cutoff,
            ).order_by(
                domain.audit_events.c.created_at,
                domain.audit_events.c.id,
            ).limit(batch_size)
            try:
                with self.retention_engine.begin() as connection:
                    result = connection.execute(
                        delete(domain.audit_events).where(domain.audit_events.c.id.in_(selected))
                    )
                    deleted_count = result.rowcount
            except SQLAlchemyError as exc:
                raise AuditError(503, "audit.retention_unavailable", "Audit retention storage is unavailable") from exc
            try:
                with self.runtime_engine.begin() as connection:
                    connection.execute(insert(domain.audit_events).values(
                        id=uuid4(),
                        workspace_id=None,
                        actor_type="system",
                        actor_user_id=None,
                        auth_method="system",
                        request_id=str(uuid4()),
                        action="audit.purged",
                        target_type="audit_events",
                        target_id=cutoff.isoformat(),
                        before=None,
                        after=None,
                        metadata={
                            "security_class": security_class,
                            "cutoff": cutoff.isoformat(),
                            "deleted_count": deleted_count,
                            "batch_size": batch_size,
                        },
                        security_class="standard",
                        created_at=now,
                    ))
            except SQLAlchemyError as exc:
                raise AuditError(503, "audit.storage_unavailable", "Audit cleanup evidence could not be stored") from exc
            batches.append({
                "security_class": security_class,
                "cutoff": cutoff.isoformat(),
                "deleted_count": deleted_count,
            })
        return {"batches": batches, "executed_at": now.isoformat()}

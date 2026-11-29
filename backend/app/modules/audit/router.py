from collections.abc import Iterator
from datetime import datetime
import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Security
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import api_key_header, require_api_key
from app.modules.audit.errors import AuditError
from app.modules.audit.service import AuditService


router = APIRouter(prefix="/api/platform/v1/audit-events", tags=["audit-events"])


def require_audit_owner(x_api_key: str | None = Security(api_key_header)) -> None:
    try:
        require_api_key(x_api_key)
    except HTTPException as exc:
        code = "audit.unauthorized" if exc.status_code == 401 else "audit.auth_unavailable"
        raise AuditError(exc.status_code, code, str(exc.detail)) from exc


class ExportRequest(BaseModel):
    workspace_id: str | None = None
    actor_user_id: str | None = None
    action: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    security_class: str | None = None
    created_from: str | None = None
    created_to: str | None = None
    limit: str = "5000"


class PurgeRequest(BaseModel):
    batch_size: str = "1000"


def get_audit_service() -> Iterator[AuditService]:
    runtime_url = os.getenv("DATABASE_URL", "")
    if not runtime_url:
        raise AuditError(503, "audit.storage_unavailable", "DATABASE_URL is not configured")
    runtime_engine = create_engine(runtime_url)
    retention_engine = None
    retention_url = os.getenv("RETENTION_DATABASE_URL", "")
    try:
        if retention_url:
            retention_engine = create_engine(retention_url)
        yield AuditService(runtime_engine, retention_engine)
    finally:
        if retention_engine:
            retention_engine.dispose()
        runtime_engine.dispose()


def _uuid(value: str | None) -> UUID | None:
    if value is None:
        return None
    try:
        return UUID(value)
    except ValueError as exc:
        raise AuditError(400, "audit.filter_invalid", f"{value} is not a valid UUID") from exc


def _datetime(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("timezone required")
        return parsed
    except ValueError as exc:
        raise AuditError(400, "audit.filter_invalid", f"{value} is not a valid timezone-aware timestamp") from exc


def _bounded_int(value: str, *, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise AuditError(400, "audit.filter_invalid", "Value must be an integer") from exc
    if parsed < minimum or parsed > maximum:
        raise AuditError(400, "audit.filter_invalid", f"Value must be between {minimum} and {maximum}")
    return parsed


def _filters(
    *,
    workspace_id: str | None,
    actor_user_id: str | None,
    action: str | None,
    target_type: str | None,
    target_id: str | None,
    security_class: str | None,
    created_from: str | None,
    created_to: str | None,
) -> dict:
    return {
        "workspace_id": _uuid(workspace_id),
        "actor_user_id": _uuid(actor_user_id),
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "security_class": security_class,
        "created_from": _datetime(created_from),
        "created_to": _datetime(created_to),
    }


@router.get("")
def list_audit_events(
    workspace_id: str | None = Query(default=None),
    actor_user_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    target_id: str | None = Query(default=None),
    security_class: str | None = Query(default=None),
    created_from: str | None = Query(default=None),
    created_to: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: str = Query(default="100"),
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    return service.list(
        **_filters(
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            security_class=security_class,
            created_from=created_from,
            created_to=created_to,
        ),
        cursor=cursor,
        limit=_bounded_int(limit, minimum=1, maximum=500),
    )


@router.get("/{event_id}")
def get_audit_event(
    event_id: str,
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    return service.get(_uuid(event_id))


@router.post("/exports", status_code=202)
def create_audit_export(
    payload: ExportRequest,
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    return service.create_export(
        **_filters(
            workspace_id=payload.workspace_id,
            actor_user_id=payload.actor_user_id,
            action=payload.action,
            target_type=payload.target_type,
            target_id=payload.target_id,
            security_class=payload.security_class,
            created_from=payload.created_from,
            created_to=payload.created_to,
        ),
        limit=_bounded_int(payload.limit, minimum=1, maximum=5000),
    )


@router.get("/exports/{export_id}")
def get_audit_export(
    export_id: str,
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    return service.get_export(_uuid(export_id))


@router.get("/exports/{export_id}/download")
def download_audit_export(
    export_id: str,
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    content = service.download_export(_uuid(export_id))
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="audit-{export_id}.csv"'},
    )


@router.post("/purge")
def purge_audit_events(
    payload: PurgeRequest,
    _: None = Depends(require_audit_owner),
    service: AuditService = Depends(get_audit_service),
):
    return service.purge(
        batch_size=_bounded_int(payload.batch_size, minimum=1, maximum=5000),
    )


def audit_error_handler(_: Request, exc: AuditError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")

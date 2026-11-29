import os
from collections.abc import Iterator
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.settings.errors import SettingsError
from app.modules.settings.service import SettingsService


router = APIRouter(prefix="/api/settings/v1", tags=["settings"])


class SettingUpdate(BaseModel):
    value: Any


class FeatureFlagUpdate(BaseModel):
    scope: Literal["global", "workspace"]
    workspace_id: str | None = None
    enabled: bool
    reason: str = Field(min_length=1)


class SnapshotRequest(BaseModel):
    workspace_id: str
    keys: list[str] | None = None
    flag_codes: list[str] | None = None


def get_settings_service() -> Iterator[SettingsService]:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise SettingsError(503, "settings.unavailable", "DATABASE_URL is not configured")
    engine = create_engine(url)
    try:
        yield SettingsService(engine)
    finally:
        engine.dispose()


def _etag_response(result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(content=result, headers={"ETag": result["etag"]})


@router.get("/definitions")
def list_definitions(_: None = Depends(require_api_key), service: SettingsService = Depends(get_settings_service)):
    return service.list_definitions()


@router.get("/effective")
def effective_setting(
    key: str = Query(...),
    workspace_id: str | None = Query(default=None),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.resolve_setting(key, workspace_id, "member"))


@router.patch("/global/{key}")
def update_global_setting(
    key: str,
    payload: SettingUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.update_setting("global", None, key, payload.value, if_match, "owner", request_id))


@router.delete("/global/{key}")
def delete_global_setting(
    key: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.delete_setting("global", None, key, if_match, "owner", request_id))


@router.patch("/workspaces/{workspace_id}/{key}")
def update_workspace_setting(
    workspace_id: str,
    key: str,
    payload: SettingUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.update_setting("workspace", workspace_id, key, payload.value, if_match, "owner", request_id))


@router.delete("/workspaces/{workspace_id}/{key}")
def delete_workspace_setting(
    workspace_id: str,
    key: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.delete_setting("workspace", workspace_id, key, if_match, "owner", request_id))


@router.get("/feature-flags")
def list_feature_flags(
    workspace_id: str | None = Query(default=None),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return {"feature_flags": service.list_flags(workspace_id)}


@router.patch("/feature-flags/{code}")
def update_feature_flag(
    code: str,
    payload: FeatureFlagUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return _etag_response(service.set_flag(
        payload.scope,
        payload.workspace_id,
        code,
        payload.enabled,
        payload.reason,
        if_match,
        "owner",
        request_id,
    ))


@router.post("/snapshots")
def create_snapshot(
    payload: SnapshotRequest,
    _: None = Depends(require_api_key),
    service: SettingsService = Depends(get_settings_service),
):
    return service.snapshot(payload.workspace_id, payload.keys, payload.flag_codes, "member")

import os
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.model_profiles import ModelProfileError, ModelProfileService


router = APIRouter(prefix="/api/agent-runner/v1/workspaces/{workspace_id}/model-profiles", tags=["model-profiles"])


class ModelProfileCreate(BaseModel):
    provider: str
    name: str
    model_id: str
    parameters: dict[str, Any] = {}
    is_default: bool = False


class ModelProfileUpdate(BaseModel):
    name: str | None = None
    model_id: str | None = None
    parameters: dict[str, Any] | None = None
    is_default: bool | None = None


def get_model_profile_service() -> Iterator[ModelProfileService]:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise ModelProfileError(503, "model_profile.storage_unavailable", "DATABASE_URL is not configured")
    engine = create_engine(url)
    try:
        yield ModelProfileService(engine)
    finally:
        engine.dispose()


def _etag_response(result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(content=result, headers={"ETag": result["etag"]})


@router.post("")
def create_profile(
    workspace_id: str,
    payload: ModelProfileCreate,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return _etag_response(service.create(
        workspace_id, payload.provider, payload.name, payload.model_id,
        payload.parameters, payload.is_default, request_id,
    ))


@router.get("")
def list_profiles(
    workspace_id: str,
    provider: str | None = Query(default=None),
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return service.list(workspace_id, provider)


@router.get("/{profile_id}")
def get_profile(
    workspace_id: str,
    profile_id: str,
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return _etag_response(service.get(profile_id, workspace_id))


@router.patch("/{profile_id}")
def update_profile(
    workspace_id: str,
    profile_id: str,
    payload: ModelProfileUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return _etag_response(service.update(
        profile_id, workspace_id, if_match,
        name=payload.name, model_id=payload.model_id, parameters=payload.parameters,
        is_default=payload.is_default, request_id=request_id,
    ))


@router.post("/{profile_id}/default")
def set_default_profile(
    workspace_id: str,
    profile_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return _etag_response(service.set_default(profile_id, workspace_id, if_match, request_id))


@router.delete("/{profile_id}", status_code=204)
def delete_profile(
    workspace_id: str,
    profile_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    service.delete(profile_id, workspace_id, if_match, request_id)
    return Response(status_code=204)


@router.post("/{profile_id}/snapshot")
def snapshot_profile(
    workspace_id: str,
    profile_id: str,
    _: None = Depends(require_api_key),
    service: ModelProfileService = Depends(get_model_profile_service),
):
    return service.snapshot(profile_id, workspace_id)

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.skill_bundles import SkillBundleError, SkillBundleService


router = APIRouter(prefix="/api/agent-runner/v1/workspaces/{workspace_id}/skill-bundles", tags=["skill-bundles"])


class SkillBundleCreate(BaseModel):
    key: str
    name: str
    description: str
    source_uri: str
    source_type: Literal["local", "git"] = "local"
    source_ref: str | None = None
    manifest: dict[str, Any]


class SkillVersionWrite(BaseModel):
    source_uri: str
    source_type: Literal["local", "git"] = "local"
    source_ref: str | None = None
    manifest: dict[str, Any]


class SkillDraftUpdate(BaseModel):
    manifest: dict[str, Any]


class SkillSnapshot(BaseModel):
    provider: str


def get_skill_bundle_service() -> Iterator[SkillBundleService]:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise SkillBundleError(503, "skill_bundle.storage_unavailable", "DATABASE_URL is not configured")
    root = Path(os.getenv("NEXA_SKILL_BUNDLE_ROOT", "/data/skill-bundles"))
    engine = create_engine(url)
    try:
        yield SkillBundleService(engine, root)
    finally:
        engine.dispose()


def _etag_response(result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(content=result, headers={"ETag": result["etag"]})


@router.post("")
def create_bundle(
    workspace_id: str,
    payload: SkillBundleCreate,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.create(workspace_id, payload.key, payload.name, payload.description, payload.source_uri, payload.manifest, request_id, source_type=payload.source_type, source_ref=payload.source_ref))


@router.get("")
def list_bundles(
    workspace_id: str,
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return service.list(workspace_id)


@router.get("/{bundle_id}")
def get_bundle(
    workspace_id: str,
    bundle_id: str,
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.get(bundle_id, workspace_id))


@router.delete("/{bundle_id}", status_code=204)
def delete_bundle(
    workspace_id: str,
    bundle_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    service.delete(bundle_id, workspace_id, if_match, request_id)
    return Response(status_code=204)


@router.get("/{bundle_id}/versions")
def list_versions(
    workspace_id: str,
    bundle_id: str,
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return service.list_versions(bundle_id, workspace_id)


@router.post("/{bundle_id}/versions")
def create_version(
    workspace_id: str,
    bundle_id: str,
    payload: SkillVersionWrite,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.create_draft(bundle_id, workspace_id, payload.source_uri, payload.manifest, if_match, request_id, source_type=payload.source_type, source_ref=payload.source_ref))


@router.get("/versions/{version_id}")
def get_version(
    workspace_id: str,
    version_id: str,
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.get_version(version_id, workspace_id))


@router.patch("/versions/{version_id}")
def update_version(
    workspace_id: str,
    version_id: str,
    payload: SkillDraftUpdate,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.update_draft(version_id, workspace_id, payload.manifest, if_match, request_id))


@router.post("/versions/{version_id}/publish")
def publish_version(
    workspace_id: str,
    version_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.publish(version_id, workspace_id, if_match, request_id))


@router.post("/versions/{version_id}/archive")
def archive_version(
    workspace_id: str,
    version_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return _etag_response(service.archive(version_id, workspace_id, if_match, request_id))


@router.post("/versions/{version_id}/snapshot")
def snapshot_version(
    workspace_id: str,
    version_id: str,
    payload: SkillSnapshot,
    _: None = Depends(require_api_key),
    service: SkillBundleService = Depends(get_skill_bundle_service),
):
    return service.snapshot(version_id, workspace_id, payload.provider)

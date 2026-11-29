import os
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Header, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.prompt_templates import PromptTemplateError, PromptTemplateService


router = APIRouter(prefix="/api/agent-runner/v1/workspaces/{workspace_id}/prompt-templates", tags=["prompt-templates"])


class PromptTemplateCreate(BaseModel):
    key: str
    name: str
    description: str
    manifest: dict[str, Any]


class PromptVersionWrite(BaseModel):
    manifest: dict[str, Any]


class PromptSnapshot(BaseModel):
    variables: dict[str, Any]


def get_prompt_template_service() -> Iterator[PromptTemplateService]:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise PromptTemplateError(503, "prompt_template.storage_unavailable", "DATABASE_URL is not configured")
    engine = create_engine(url)
    try:
        yield PromptTemplateService(engine)
    finally:
        engine.dispose()


def _etag_response(result: dict[str, Any]) -> JSONResponse:
    return JSONResponse(content=result, headers={"ETag": result["etag"]})


@router.post("")
def create_template(
    workspace_id: str,
    payload: PromptTemplateCreate,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.create(workspace_id, payload.key, payload.name, payload.description, payload.manifest, request_id))


@router.get("")
def list_templates(
    workspace_id: str,
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return service.list(workspace_id)


@router.get("/{template_id}")
def get_template(
    workspace_id: str,
    template_id: str,
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.get(template_id, workspace_id))


@router.delete("/{template_id}", status_code=204)
def delete_template(
    workspace_id: str,
    template_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    service.delete(template_id, workspace_id, if_match, request_id)
    return Response(status_code=204)


@router.get("/{template_id}/versions")
def list_versions(
    workspace_id: str,
    template_id: str,
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return service.list_versions(template_id, workspace_id)


@router.post("/{template_id}/versions")
def create_version(
    workspace_id: str,
    template_id: str,
    payload: PromptVersionWrite,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.create_draft(template_id, workspace_id, payload.manifest, if_match, request_id))


@router.get("/versions/{version_id}")
def get_version(
    workspace_id: str,
    version_id: str,
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.get_version(version_id, workspace_id))


@router.patch("/versions/{version_id}")
def update_version(
    workspace_id: str,
    version_id: str,
    payload: PromptVersionWrite,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.update_draft(version_id, workspace_id, payload.manifest, if_match, request_id))


@router.post("/versions/{version_id}/publish")
def publish_version(
    workspace_id: str,
    version_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.publish(version_id, workspace_id, if_match, request_id))


@router.post("/versions/{version_id}/archive")
def archive_version(
    workspace_id: str,
    version_id: str,
    if_match: str | None = Header(default=None, alias="If-Match"),
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return _etag_response(service.archive(version_id, workspace_id, if_match, request_id))


@router.post("/versions/{version_id}/snapshot")
def snapshot_version(
    workspace_id: str,
    version_id: str,
    payload: PromptSnapshot,
    _: None = Depends(require_api_key),
    service: PromptTemplateService = Depends(get_prompt_template_service),
):
    return service.snapshot(version_id, workspace_id, payload.variables)

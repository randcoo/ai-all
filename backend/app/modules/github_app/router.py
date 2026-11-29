import os
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.github_publication_adapter import UrllibGitHubClient
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.secrets import EnvironmentSecretResolver
from app.modules.github_app.service import GitHubAppService


router = APIRouter(prefix='/api/integrations/v1/github', tags=['github-app'])


class EnterpriseCreate(BaseModel):
    host: str
    display_name: str


class AppConfigCreate(BaseModel):
    client_id: str
    private_key_ref: str
    webhook_secret_ref: str
    permissions: dict[str, Any]
    events: list[str]


class InstallationCreate(BaseModel):
    github_installation_id: int
    account_login: str
    account_type: str
    permissions: dict[str, Any]


class BindingCreate(BaseModel):
    installation_id: str
    is_primary: bool = False


class ServiceAccountCreate(BaseModel):
    enterprise_id: str
    access_mode: str
    token_secret_ref: str


class RepositoryCreate(BaseModel):
    enterprise_id: str
    github_repo_id: int
    owner: str
    name: str
    default_branch: str
    access_mode: str
    installation_id: str | None = None
    service_account_connection_id: str | None = None


def get_github_app_service() -> Iterator[GitHubAppService]:
    url = os.getenv('DATABASE_URL', '')
    if not url:
        from app.modules.github_app.errors import GitHubAppError
        raise GitHubAppError(503, 'github_app.storage_unavailable', 'DATABASE_URL is not configured')
    engine = create_engine(url)
    resolver = EnvironmentSecretResolver()
    try:
        yield GitHubAppService(
            engine,
            GitHubAppClient(engine, resolver, UrllibGitHubClient()),
            resolver,
        )
    finally:
        engine.dispose()


@router.post('/enterprises')
def create_enterprise(
    payload: EnterpriseCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.create_enterprise(payload.host, payload.display_name, request_id)


@router.post('/enterprises/{enterprise_id}/app-config')
def create_app_config(
    enterprise_id: str,
    payload: AppConfigCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.create_app_config(
        enterprise_id, payload.client_id, payload.private_key_ref, payload.webhook_secret_ref,
        payload.permissions, payload.events, request_id,
    )


@router.post('/app-configs/{app_config_id}/installations')
def create_installation(
    app_config_id: str,
    payload: InstallationCreate,
    enterprise_id: str = Header(..., alias='X-GitHub-Enterprise-ID'),
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.create_installation(
        enterprise_id, app_config_id, payload.github_installation_id,
        payload.account_login, payload.account_type, payload.permissions, request_id,
    )


@router.post('/workspaces/{workspace_id}/bindings')
def bind_workspace(
    workspace_id: str,
    payload: BindingCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.bind_workspace(workspace_id, payload.installation_id, payload.is_primary, request_id)


@router.get('/workspaces/{workspace_id}/bindings')
def list_bindings(
    workspace_id: str,
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.list_bindings(workspace_id)


@router.post('/workspaces/{workspace_id}/service-accounts')
def create_service_account(
    workspace_id: str,
    payload: ServiceAccountCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.create_service_account(
        workspace_id, payload.enterprise_id, payload.access_mode,
        payload.token_secret_ref, request_id=request_id,
    )


@router.post('/workspaces/{workspace_id}/repositories')
def register_repository(
    workspace_id: str,
    payload: RepositoryCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: GitHubAppService = Depends(get_github_app_service),
):
    return service.register_repository(
        workspace_id, payload.enterprise_id, payload.github_repo_id,
        payload.owner, payload.name, payload.default_branch, payload.access_mode,
        payload.installation_id, payload.service_account_connection_id, request_id,
    )


@router.post('/webhooks/{enterprise_id}')
async def accept_webhook(
    enterprise_id: str,
    request: Request,
    x_github_delivery: str = Header(..., alias='X-GitHub-Delivery'),
    x_github_event: str = Header(..., alias='X-GitHub-Event'),
    x_hub_signature_256: str | None = Header(default=None, alias='X-Hub-Signature-256'),
    service: GitHubAppService = Depends(get_github_app_service),
):
    body = await request.body()
    return service.accept_webhook(
        enterprise_id, body, x_hub_signature_256, x_github_delivery,
        x_github_event, request.headers.get('X-GitHub-Action') or None,
    )

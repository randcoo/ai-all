import os
from collections.abc import Iterator
from datetime import datetime

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.provider_credentials.errors import CredentialError
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.service import CredentialService, UnavailableCredentialValidator


router = APIRouter(prefix="/api/integrations/v1/provider-credentials", tags=["provider-credentials"])


class CredentialWrite(BaseModel):
    provider: str
    secret: str
    expires_at: datetime | None = None


def get_credential_service() -> Iterator[CredentialService]:
    database_url = os.getenv("DATABASE_URL", "")
    user_id = os.getenv("BOOTSTRAP_USER_ID", "")
    if not database_url:
        raise CredentialError(503, "credential.storage_unavailable", "DATABASE_URL is not configured")
    if not user_id:
        raise CredentialError(503, "credential.identity_unavailable", "BOOTSTRAP_USER_ID is not configured")
    try:
        kek = LocalKekProvider.from_env()
    except KekUnavailableError as exc:
        raise CredentialError(503, "credential.kek_unavailable", "KEK is not configured") from exc
    engine = create_engine(database_url)
    try:
        yield CredentialService(engine, kek, UnavailableCredentialValidator())
    finally:
        engine.dispose()


def _user_id() -> str:
    user_id = os.getenv("BOOTSTRAP_USER_ID", "")
    if not user_id:
        raise CredentialError(503, "credential.identity_unavailable", "BOOTSTRAP_USER_ID is not configured")
    return user_id


@router.post("")
def create_credential(
    payload: CredentialWrite,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: CredentialService = Depends(get_credential_service),
):
    return service.create(_user_id(), payload.provider, payload.secret, payload.expires_at, request_id)


@router.post("/rotate")
def rotate_credential(
    payload: CredentialWrite,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: CredentialService = Depends(get_credential_service),
):
    return service.rotate(_user_id(), payload.provider, payload.secret, payload.expires_at, request_id)


@router.get("")
def list_credentials(
    provider: str | None = Query(default=None),
    _: None = Depends(require_api_key),
    service: CredentialService = Depends(get_credential_service),
):
    return service.list(_user_id(), provider)


@router.get("/{credential_id}")
def get_credential(
    credential_id: str,
    _: None = Depends(require_api_key),
    service: CredentialService = Depends(get_credential_service),
):
    return service.get(credential_id, _user_id())


@router.post("/{credential_id}/revoke")
def revoke_credential(
    credential_id: str,
    request_id: str | None = Header(default=None, alias="X-Request-ID"),
    _: None = Depends(require_api_key),
    service: CredentialService = Depends(get_credential_service),
):
    return service.revoke(credential_id, _user_id(), request_id)

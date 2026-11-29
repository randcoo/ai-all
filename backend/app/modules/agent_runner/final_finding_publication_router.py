import os
from collections.abc import Iterator
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.final_finding_publication import FinalFindingPublicationService
from app.modules.agent_runner.publication_contracts import PublicationError
from app.modules.agent_runner.github_publication_adapter import (
    GhesPublicationAdapter,
    UrllibGitHubClient,
)
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.secrets import EnvironmentSecretResolver
from app.modules.github_app.service import GitHubAppService


router = APIRouter(prefix="/api/agent-runner/v1", tags=["final-finding-publication"])


class PublishRequest(BaseModel):
    language: Literal["en", "zh", "ko"] = "en"


def get_publication_service() -> Iterator[FinalFindingPublicationService]:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise PublicationError(503, "publication.storage_unavailable", "DATABASE_URL is not configured")
    engine = create_engine(database_url)
    resolver = EnvironmentSecretResolver()
    try:
        app_service = GitHubAppService(
            engine,
            GitHubAppClient(engine, resolver, UrllibGitHubClient()),
            resolver,
        )
        adapter = GhesPublicationAdapter(
            engine,
            app_service,
            resolver,
            UrllibGitHubClient(),
        )
        yield FinalFindingPublicationService(engine, adapter)
    finally:
        engine.dispose()


def _actor() -> str:
    actor = os.getenv("BOOTSTRAP_USER_ID", "")
    if not actor:
        raise PublicationError(503, "publication.identity_unavailable", "BOOTSTRAP_USER_ID is not configured")
    return actor


@router.post("/final-findings/{finding_id}/publish")
def publish_finding(
    finding_id: UUID,
    payload: PublishRequest,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.publish(str(finding_id), _actor(), payload.language)


@router.post("/final-findings/{finding_id}/approve-and-publish")
def approve_and_publish_finding(
    finding_id: UUID,
    payload: PublishRequest,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.approve_and_publish(str(finding_id), _actor(), payload.language)


@router.get("/final-findings/{finding_id}/publication")
def publication_status(
    finding_id: UUID,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.status(str(finding_id))


@router.post("/review-jobs/{job_id}/publish")
def publish_job(
    job_id: UUID,
    payload: PublishRequest,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.publish_batch(str(job_id), _actor(), payload.language)


@router.post("/review-jobs/{job_id}/retry-failed")
def retry_failed_publications(
    job_id: UUID,
    payload: PublishRequest,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.retry_failed(str(job_id), _actor(), payload.language)


@router.post("/admin/final-finding-publications/recover")
def recover_publications(
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.recover_stale(_actor())


@router.post("/review-jobs/{job_id}/request-changes")
def request_changes(
    job_id: UUID,
    payload: PublishRequest,
    _: None = Depends(require_api_key),
    service: FinalFindingPublicationService = Depends(get_publication_service),
):
    return service.request_changes(str(job_id), _actor(), payload.language)

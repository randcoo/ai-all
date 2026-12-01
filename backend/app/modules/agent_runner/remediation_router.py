import os
from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.github_publication_adapter import GhesPublicationAdapter, UrllibGitHubClient
from app.modules.agent_runner.remediation import RemediationError, RemediationService
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.secrets import EnvironmentSecretResolver
from app.modules.github_app.service import GitHubAppService


router = APIRouter(prefix="/api/agent-runner/v1", tags=["remediation"])


class RemediationStart(BaseModel):
    required_checks: list[str] = Field(min_length=1, max_length=20)


class RemediationComplete(BaseModel):
    files: dict[str, str] = Field(min_length=1, max_length=100)
    summary: str = Field(min_length=1, max_length=4000)


class RemediationReview(BaseModel):
    review_job_id: UUID


class RemediationHeartbeat(BaseModel):
    worker_name: str = Field(min_length=1, max_length=200)


class RemediationClaim(BaseModel):
    worker_name: str = Field(min_length=1, max_length=200)


def get_remediation_service() -> Iterator[RemediationService]:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise RemediationError(503, "remediation.storage_unavailable", "DATABASE_URL is not configured")
    engine = create_engine(database_url)
    resolver = EnvironmentSecretResolver()
    app_service = GitHubAppService(engine, GitHubAppClient(engine, resolver, UrllibGitHubClient()), resolver)
    adapter = GhesPublicationAdapter(engine, app_service, resolver, UrllibGitHubClient())
    try:
        yield RemediationService(engine, adapter)
    finally:
        engine.dispose()


def _actor() -> str:
    actor = os.getenv("BOOTSTRAP_USER_ID", "")
    if not actor:
        raise RemediationError(503, "remediation.identity_unavailable", "BOOTSTRAP_USER_ID is not configured")
    return actor


@router.post("/review-jobs/{job_id}/remediation")
def start_remediation(
    job_id: UUID, payload: RemediationStart, _: None = Depends(require_api_key),
    service: RemediationService = Depends(get_remediation_service),
):
    return service.start(str(job_id), _actor(), payload.required_checks)


@router.get("/remediation-runs/{run_id}")
def get_remediation(run_id: UUID, _: None = Depends(require_api_key), service: RemediationService = Depends(get_remediation_service)):
    return service.get(str(run_id))


@router.get("/review-jobs/{job_id}/remediation")
def list_remediation(job_id: UUID, _: None = Depends(require_api_key), service: RemediationService = Depends(get_remediation_service)):
    return {"runs": service.list_for_job(str(job_id))}


@router.post("/remediation-runs/claim")
def claim_remediation(payload: RemediationClaim, _: None = Depends(require_api_key), service: RemediationService = Depends(get_remediation_service)):
    return service.claim(payload.worker_name)


@router.post("/remediation-runs/{run_id}/heartbeat")
def heartbeat_remediation(
    run_id: UUID, payload: RemediationHeartbeat, _: None = Depends(require_api_key),
    service: RemediationService = Depends(get_remediation_service),
):
    return service.heartbeat(str(run_id), payload.worker_name)


@router.post("/remediation-runs/{run_id}/complete")
def complete_remediation(
    run_id: UUID, payload: RemediationComplete,
    worker_name: str = Header(..., alias="X-Worker-Name", max_length=200),
    _: None = Depends(require_api_key), service: RemediationService = Depends(get_remediation_service),
):
    return service.complete(str(run_id), worker_name, payload.files, payload.summary)


@router.post("/remediation-runs/{run_id}/review")
def record_remediation_review(
    run_id: UUID, payload: RemediationReview, _: None = Depends(require_api_key),
    service: RemediationService = Depends(get_remediation_service),
):
    return service.record_review(str(run_id), str(payload.review_job_id))


@router.post("/remediation-runs/{run_id}/merge")
def merge_remediation(run_id: UUID, _: None = Depends(require_api_key), service: RemediationService = Depends(get_remediation_service)):
    return service.try_merge(str(run_id))

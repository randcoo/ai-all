import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

from app.core.config import QODER_COMMAND, QODER_MAX_TURNS, WORK_ROOT
from app.core.security import require_api_key
from app.modules.agent_runner.final_findings import FinalFindingService
from app.modules.agent_runner.provider_execution import CodexAdapter, QoderAdapter
from app.modules.agent_runner.review_queue import ReviewQueueService
from app.modules.agent_runner.synthesis_service import ReviewSynthesisService, SynthesisError
from app.modules.agent_runner.synthesis_contracts import FindingEvidence, LocalizedFinding
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.service import CredentialService, UnavailableCredentialValidator


router = APIRouter(prefix="/api/agent-runner/v1", tags=["review-synthesis"])


class SynthesisRequest(BaseModel):
    model_profile_id: UUID
    prompt_version_id: UUID
    repository_path: str = Field(min_length=1, max_length=4096)


class FinalFindingUpdate(BaseModel):
    severity: Literal["p0", "p1", "p2", "p3"] | None = None
    issue_type: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    path: str | None = Field(default=None, min_length=1, max_length=1024)
    line: int | None = Field(default=None, gt=0)
    side: Literal["left", "right"] | None = None
    body: str | None = Field(default=None, min_length=1, max_length=10_000)
    suggestion: str | None = Field(default=None, min_length=1, max_length=10_000)
    translations: dict[str, LocalizedFinding] | None = None
    reviewer_note: str | None = Field(default=None, max_length=4000)


class FinalFindingDecision(BaseModel):
    decision: Literal["approved", "rejected", "request_changes"]
    reviewer_note: str | None = Field(default=None, max_length=4000)


class ManualFindingCreate(BaseModel):
    severity: Literal["p0", "p1", "p2", "p3"]
    issue_type: str = Field(pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    title: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=1024)
    line: int = Field(gt=0)
    side: Literal["left", "right"]
    body: str = Field(min_length=1, max_length=10_000)
    suggestion: str = Field(min_length=1, max_length=10_000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence: list[FindingEvidence] = Field(default_factory=list)
    translations: dict[str, LocalizedFinding] = Field(default_factory=dict)
    source_finding_ids: list[UUID] = Field(default_factory=list)
    rationale: str = Field(default="Manual source link", min_length=1, max_length=4000)


def _engine() -> Any:
    url = os.getenv("DATABASE_URL", "")
    if not url:
        raise SynthesisError(503, "synthesis.storage_unavailable", "DATABASE_URL is not configured")
    return create_engine(url)


def _kek() -> LocalKekProvider:
    try:
        return LocalKekProvider.from_env()
    except KekUnavailableError as exc:
        raise SynthesisError(503, "synthesis.kek_unavailable", "Credential encryption key is not configured") from exc


def _adapters() -> dict[str, Any]:
    profile = os.getenv("CODEX_PERMISSION_PROFILE_PATH", "").strip()
    return {
        "qoder": QoderAdapter(command=QODER_COMMAND, max_turns=QODER_MAX_TURNS),
        "codex": CodexAdapter(
            command=os.getenv("CODEX_COMMAND", "codex"),
            permission_profile_path=Path(profile) if profile else None,
        ),
    }


def get_synthesis_service() -> Iterator[ReviewSynthesisService]:
    engine = _engine()
    try:
        queue = ReviewQueueService(engine)
        credentials = CredentialService(engine, _kek(), UnavailableCredentialValidator())
        yield ReviewSynthesisService(queue, credentials, _adapters(), WORK_ROOT)
    finally:
        engine.dispose()


def get_final_finding_service() -> Iterator[FinalFindingService]:
    engine = _engine()
    try:
        yield FinalFindingService(engine)
    finally:
        engine.dispose()


def _actor() -> str:
    actor = os.getenv("BOOTSTRAP_USER_ID", "")
    if not actor:
        raise SynthesisError(503, "synthesis.identity_unavailable", "BOOTSTRAP_USER_ID is not configured")
    return actor


def _with_etag(response: Response, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("etag"):
        response.headers["ETag"] = payload["etag"]
    return payload


@router.post("/review-jobs/{job_id}/synthesis")
def synthesize(
    job_id: UUID,
    payload: SynthesisRequest,
    _: None = Depends(require_api_key),
    service: ReviewSynthesisService = Depends(get_synthesis_service),
):
    return service.synthesize(
        str(job_id),
        str(payload.model_profile_id),
        str(payload.prompt_version_id),
        Path(payload.repository_path),
    )


@router.get("/review-jobs/{job_id}/synthesis-runs")
def list_runs(
    job_id: UUID,
    _: None = Depends(require_api_key),
    service: ReviewSynthesisService = Depends(get_synthesis_service),
):
    return service.list_runs(str(job_id))


@router.get("/synthesis-runs/{run_id}")
def get_run(
    run_id: UUID,
    _: None = Depends(require_api_key),
    service: ReviewSynthesisService = Depends(get_synthesis_service),
):
    return service.get_run(str(run_id))


@router.post("/review-jobs/{job_id}/manual-synthesis")
def manual_synthesis(
    job_id: UUID,
    _: None = Depends(require_api_key),
    service: ReviewSynthesisService = Depends(get_synthesis_service),
):
    return service.enable_manual_fallback(str(job_id), _actor())


@router.get("/review-jobs/{job_id}/final-findings")
def list_final_findings(
    job_id: UUID,
    _: None = Depends(require_api_key),
    service: FinalFindingService = Depends(get_final_finding_service),
):
    return service.list(str(job_id))


@router.post("/review-jobs/{job_id}/final-findings")
def create_manual_final_finding(
    job_id: UUID,
    payload: ManualFindingCreate,
    _: None = Depends(require_api_key),
    service: FinalFindingService = Depends(get_final_finding_service),
):
    return service.create_manual(str(job_id), _actor(), payload.model_dump(mode="json", exclude_unset=True))


@router.get("/final-findings/{finding_id}")
def get_final_finding(
    finding_id: UUID,
    response: Response,
    _: None = Depends(require_api_key),
    service: FinalFindingService = Depends(get_final_finding_service),
):
    return _with_etag(response, service.get(str(finding_id)))


@router.patch("/final-findings/{finding_id}")
def update_final_finding(
    finding_id: UUID,
    payload: FinalFindingUpdate,
    response: Response,
    if_match: str = Header(..., alias="If-Match"),
    _: None = Depends(require_api_key),
    service: FinalFindingService = Depends(get_final_finding_service),
):
    changes = payload.model_dump(mode="json", exclude_unset=True)
    if changes.get("translations") is None:
        changes["translations"] = {}
    return _with_etag(
        response,
        service.update(str(finding_id), _actor(), changes, if_match),
    )


@router.post("/final-findings/{finding_id}/decision")
def decide_final_finding(
    finding_id: UUID,
    payload: FinalFindingDecision,
    response: Response,
    if_match: str = Header(..., alias="If-Match"),
    _: None = Depends(require_api_key),
    service: FinalFindingService = Depends(get_final_finding_service),
):
    return _with_etag(
        response,
        service.decide(
            str(finding_id),
            _actor(),
            payload.decision,
            payload.reviewer_note,
            if_match,
        ),
    )

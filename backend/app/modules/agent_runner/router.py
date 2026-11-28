import json
import sqlite3

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Path, Request
from fastapi.responses import JSONResponse

from app.core.config import GITHUB_WEBHOOK_SECRET, PUBLIC_BASE_URL
from app.core.security import require_api_key
from app.modules.agent_runner.db import (
    get_job,
    get_job_detail,
    list_jobs,
    set_finding_decision,
    update_finding,
)
from app.modules.agent_runner.github import verify_webhook_signature
from app.modules.agent_runner.models import ReviewRequest
from app.modules.agent_runner.polling import poll_configured_repositories
from app.modules.agent_runner.publication import (
    approve_and_publish_finding,
    publish_approved_findings,
    request_changes,
    retry_and_publish_failed_findings,
)
from app.modules.agent_runner.reviews import (
    FindingDecision,
    FindingUpdate,
    PublishRequest,
    RequestChangesRequest,
)
from app.modules.agent_runner.tasks import enqueue_review
from app.modules.agent_runner.worker import get_worker_status

router = APIRouter(prefix="/api/agent-runner/v1", tags=["agent-runner"])


@router.post("/reviews", status_code=202)
def create_review(
    payload: ReviewRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    _: None = Depends(require_api_key),
) -> dict[str, str]:
    try:
        job_id = enqueue_review(payload, idempotency_key)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="SQLite is unavailable") from exc

    return {
        "id": job_id,
        "status": "queued",
        "status_url": f"{PUBLIC_BASE_URL}/api/agent-runner/v1/reviews/{job_id}",
    }


@router.post("/webhooks/github", response_model=None)
async def github_webhook(request: Request) -> dict | JSONResponse:
    if not GITHUB_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=503,
            detail="GITHUB_WEBHOOK_SECRET is not configured",
        )

    raw_body = await request.body()
    try:
        verify_webhook_signature(
            raw_body,
            request.headers.get("X-Hub-Signature-256"),
            GITHUB_WEBHOOK_SECRET,
        )
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    event = request.headers.get("X-GitHub-Event")
    if event == "ping":
        return {"status": "ok"}
    if event != "pull_request":
        return {"status": "ignored"}

    delivery_id = request.headers.get("X-GitHub-Delivery")
    if not delivery_id:
        raise HTTPException(status_code=400, detail="X-GitHub-Delivery is required")

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Webhook payload must be an object")

    if payload.get("action") not in {"opened", "synchronize", "reopened"}:
        return {"status": "ignored"}

    try:
        review_payload = ReviewRequest(
            repository=payload["repository"]["full_name"],
            pr_number=payload["pull_request"]["number"],
            base_branch=payload["pull_request"]["base"]["ref"],
            head_sha=payload["pull_request"]["head"]["sha"],
            source="github_webhook",
            comment_enabled=False,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid pull_request payload",
        ) from exc

    try:
        job_id = enqueue_review(review_payload, f"github:{delivery_id}")
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="SQLite is unavailable") from exc

    return JSONResponse(
        status_code=202,
        content={
            "status": "queued",
            "job_id": job_id,
            "status_url": (
                f"{PUBLIC_BASE_URL}/api/agent-runner/v1/reviews/{job_id}"
            ),
        },
    )


@router.get("/reviews/{job_id}")
def read_review(
    job_id: str = Path(..., pattern=r"^[0-9a-fA-F-]{36}$"),
    _: None = Depends(require_api_key),
) -> dict:
    record = get_job(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return record


@router.post("/admin/poll")
def admin_pull_requests(_: None = Depends(require_api_key)) -> dict:
    results = poll_configured_repositories()
    if not results:
        raise HTTPException(status_code=409, detail="GitHub polling is not configured")
    return {"results": results}


@router.get("/admin/jobs")
def admin_list_jobs(_: None = Depends(require_api_key)) -> dict:
    return {"jobs": list_jobs()}


@router.get("/admin/workers")
def admin_worker_status(_: None = Depends(require_api_key)) -> dict:
    jobs = list_jobs()
    status = get_worker_status()
    status["queued_jobs"] = sum(job["status"] == "queued" for job in jobs)
    status["running_jobs"] = sum(job["status"] == "running" for job in jobs)
    return status


@router.get("/admin/jobs/{job_id}")
def admin_job_detail(
    job_id: str,
    _: None = Depends(require_api_key),
) -> dict:
    record = get_job_detail(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return record


@router.patch("/admin/findings/{finding_id}")
def admin_update_finding(
    finding_id: str,
    payload: FindingUpdate,
    _: None = Depends(require_api_key),
) -> dict:
    try:
        finding = update_finding(
            finding_id,
            **payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding


@router.post("/admin/findings/{finding_id}/decision")
def admin_decide_finding(
    finding_id: str,
    payload: FindingDecision,
    _: None = Depends(require_api_key),
) -> dict:
    try:
        finding = set_finding_decision(
            finding_id,
            decision=payload.decision,
            reviewer_note=payload.reviewer_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding


@router.post("/admin/findings/{finding_id}/publish")
def admin_publish_finding(
    finding_id: str,
    payload: PublishRequest = Body(default_factory=PublishRequest),
    _: None = Depends(require_api_key),
) -> dict:
    try:
        return approve_and_publish_finding(finding_id, payload.language)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/admin/jobs/{job_id}/publish")
def admin_publish_job(
    job_id: str,
    payload: PublishRequest = Body(default_factory=PublishRequest),
    _: None = Depends(require_api_key),
) -> dict:
    try:
        return publish_approved_findings(job_id, payload.language)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/admin/jobs/{job_id}/retry-failed")
def admin_retry_failed_job(
    job_id: str,
    payload: PublishRequest = Body(default_factory=PublishRequest),
    _: None = Depends(require_api_key),
) -> dict:
    try:
        return retry_and_publish_failed_findings(job_id, payload.language)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/admin/jobs/{job_id}/request-changes")
def admin_request_changes(
    job_id: str,
    payload: RequestChangesRequest = Body(default_factory=RequestChangesRequest),
    _: None = Depends(require_api_key),
) -> dict:
    try:
        return request_changes(job_id, payload.language)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

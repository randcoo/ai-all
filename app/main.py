import json
import secrets
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import JSONResponse

from app.config import (
    API_KEY,
    GITHUB_WEBHOOK_SECRET,
    PUBLIC_BASE_URL,
    WORKER_ENABLED,
)
from app.db import get_job, init_db, requeue_running_jobs
from app.github import verify_webhook_signature
from app.models import ReviewRequest
from app.tasks import enqueue_review
from app.worker import start_workers, stop_workers


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if not API_KEY:
        raise RuntimeError("API_KEY must be set")
    init_db()
    requeue_running_jobs()
    workers = start_workers() if WORKER_ENABLED else None
    try:
        yield
    finally:
        if workers:
            stop_workers(*workers)


app = FastAPI(title="Remote PR Review Service", version="0.2.0", lifespan=lifespan)


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if not API_KEY:
        raise HTTPException(status_code=503, detail="API_KEY is not configured")
    if not x_api_key or not secrets.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/reviews", status_code=202)
def create_review(
    payload: ReviewRequest,
    idempotency_key: str | None = Header(default=None),
    _: None = Depends(require_api_key),
) -> dict[str, str]:
    try:
        job_id = enqueue_review(payload, idempotency_key)
    except sqlite3.Error as exc:
        raise HTTPException(status_code=503, detail="SQLite is unavailable") from exc

    return {
        "id": job_id,
        "status": "queued",
        "status_url": f"{PUBLIC_BASE_URL}/v1/reviews/{job_id}",
    }


@app.post("/webhooks/github", response_model=None)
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
            comment_enabled=True,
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
            "status_url": f"{PUBLIC_BASE_URL}/v1/reviews/{job_id}",
        },
    )


@app.get("/v1/reviews/{job_id}")
def read_review(
    job_id: str = Path(..., pattern=r"^[0-9a-fA-F-]{36}$"),
    _: None = Depends(require_api_key),
) -> dict:
    record = get_job(job_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return record

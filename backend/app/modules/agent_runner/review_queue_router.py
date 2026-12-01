import os
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy import create_engine

from app.core.security import require_api_key
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService


router = APIRouter(prefix='/api/agent-runner/v1', tags=['review-queue'])


class PlanCreate(BaseModel):
    key: str
    name: str
    description: str


class PlanItemCreate(BaseModel):
    role: str
    required: bool = True
    order: int
    worker_profile_id: str
    model_profile_id: str
    prompt_version_id: str | None = None
    skill_version_id: str | None = None


class JobCreate(BaseModel):
    repository_id: str
    pr_number: int
    base_branch: str
    head_sha: str
    plan_id: str
    diff: str
    pr_title: str = ''
    pr_body: str = ''
    mode: str = 'standard'
    custom_prompt: str | None = None
    source: str = 'api'
    automation_created: bool = False


class WorkerRegister(BaseModel):
    pod_name: str
    worker_profile_id: str | None = None
    image_version: str


class HeartbeatRequest(BaseModel):
    task_id: str


class TaskComplete(BaseModel):
    result: dict[str, Any]
    raw_output: str | None = None
    summary: str | None = None


class TaskFail(BaseModel):
    error_class: str
    error: str


def get_review_queue_service() -> Iterator[ReviewQueueService]:
    url = os.getenv('DATABASE_URL', '')
    if not url:
        raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'DATABASE_URL is not configured')
    engine = create_engine(url)
    try:
        yield ReviewQueueService(engine)
    finally:
        engine.dispose()


def _actor() -> str:
    actor = os.getenv('BOOTSTRAP_USER_ID', '')
    if not actor:
        raise ReviewQueueError(503, 'review_queue.identity_unavailable', 'BOOTSTRAP_USER_ID is not configured')
    return actor


@router.post('/workspaces/{workspace_id}/review-plans')
def create_plan(
    workspace_id: str,
    payload: PlanCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.create_plan(workspace_id, payload.key, payload.name, payload.description, request_id)


@router.post('/review-plans/{plan_id}/items')
def add_plan_item(
    plan_id: str,
    payload: PlanItemCreate,
    workspace_id: str = Header(..., alias='X-Workspace-ID'),
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.add_plan_item(
        plan_id, workspace_id, payload.role, payload.required, payload.order,
        payload.worker_profile_id, payload.model_profile_id,
        payload.prompt_version_id, payload.skill_version_id, request_id,
    )


@router.post('/workspaces/{workspace_id}/review-jobs')
def create_job(
    workspace_id: str,
    payload: JobCreate,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.create_job(
        workspace_id, payload.repository_id, payload.pr_number, payload.base_branch,
        payload.head_sha, payload.plan_id, _actor(), payload.diff, payload.mode,
        payload.custom_prompt, payload.source, request_id, payload.pr_title, payload.pr_body,
        payload.automation_created,
    )


@router.get('/workspaces/{workspace_id}/review-jobs')
def list_jobs(
    workspace_id: str,
    limit: int = 100,
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return {'jobs': service.list_jobs(workspace_id, limit)}


@router.get('/review-jobs/{job_id}')
def get_job(
    job_id: str,
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.get_job_metadata(job_id)


@router.get('/review-jobs/{job_id}/tasks')
def list_tasks(
    job_id: str,
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.list_tasks(job_id)


@router.get('/admin/workers')
def list_workers(
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.list_workers()


@router.post('/workers/register')
def register_worker(
    payload: WorkerRegister,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.register_worker(payload.pod_name, payload.worker_profile_id, payload.image_version, request_id)


@router.post('/workers/{worker_id}/claim')
def claim_task(
    worker_id: str,
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.claim(worker_id)


@router.post('/workers/{worker_id}/heartbeat')
def heartbeat(
    worker_id: str,
    payload: HeartbeatRequest,
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.heartbeat(worker_id, payload.task_id)


@router.post('/tasks/{task_id}/complete')
def complete_task(
    task_id: str,
    payload: TaskComplete,
    worker_id: str = Header(..., alias='X-Worker-ID'),
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.complete(task_id, worker_id, payload.result, payload.raw_output, payload.summary, request_id)


@router.post('/tasks/{task_id}/fail')
def fail_task(
    task_id: str,
    payload: TaskFail,
    worker_id: str = Header(..., alias='X-Worker-ID'),
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.fail(task_id, worker_id, payload.error_class, payload.error, request_id)


@router.post('/tasks/{task_id}/retry')
def retry_task(
    task_id: str,
    request_id: str | None = Header(default=None, alias='X-Request-ID'),
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return service.retry(task_id, _actor(), request_id)


@router.post('/admin/review-queue/reap')
def reap_tasks(
    _: None = Depends(require_api_key),
    service: ReviewQueueService = Depends(get_review_queue_service),
):
    return {'recovered': service.reap()}

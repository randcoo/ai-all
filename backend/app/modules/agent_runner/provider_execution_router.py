import os
from collections.abc import Iterator
from pathlib import Path

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import create_engine

from app.core.config import QODER_COMMAND, QODER_MAX_TURNS, WORK_ROOT
from app.core.security import require_api_key
from app.modules.agent_runner.provider_execution import (
    CodexAdapter,
    ProviderExecutionService,
    QoderAdapter,
)
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.service import (
    CredentialService,
    UnavailableCredentialValidator,
)


router = APIRouter(
    prefix="/api/agent-runner/v1",
    tags=["provider-execution"],
)


class ExecutionRequest(BaseModel):
    repository_path: str = Field(..., min_length=1, max_length=4096)


def get_provider_execution_service() -> Iterator[ProviderExecutionService]:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url:
        raise ReviewQueueError(
            503,
            "review_queue.storage_unavailable",
            "DATABASE_URL is not configured",
        )
    try:
        kek = LocalKekProvider.from_env()
    except KekUnavailableError as exc:
        raise ReviewQueueError(
            503,
            "execution.kek_unavailable",
            "Credential encryption key is not configured",
        ) from exc
    profile = os.getenv("CODEX_PERMISSION_PROFILE_PATH", "").strip()
    engine = create_engine(database_url)
    try:
        queue = ReviewQueueService(engine)
        credentials = CredentialService(
            engine,
            kek,
            UnavailableCredentialValidator(),
        )
        yield ProviderExecutionService(
            queue,
            credentials,
            {
                "qoder": QoderAdapter(
                    command=QODER_COMMAND,
                    max_turns=QODER_MAX_TURNS,
                ),
                "codex": CodexAdapter(
                    command=os.getenv("CODEX_COMMAND", "codex"),
                    permission_profile_path=Path(profile) if profile else None,
                ),
            },
            WORK_ROOT,
        )
    finally:
        engine.dispose()


@router.post("/tasks/{task_id}/execute")
def execute_task(
    task_id: str,
    payload: ExecutionRequest,
    worker_id: str = Header(..., alias="X-Worker-ID"),
    _: None = Depends(require_api_key),
    service: ProviderExecutionService = Depends(get_provider_execution_service),
):
    return service.execute(task_id, worker_id, Path(payload.repository_path))

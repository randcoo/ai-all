from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.core.security as security
import app.main as main
import app.modules.agent_runner.provider_execution_router as execution_router
from app.modules.agent_runner.provider_execution import ProviderExecutionError
from app.modules.agent_runner.review_queue import ReviewQueueError


PREFIX = "/api/agent-runner/v1/tasks"


class FakeExecutionService:
    def __init__(self) -> None:
        self.call = None

    def execute(self, task_id, worker_id, repository_path):
        self.call = (task_id, worker_id, repository_path)
        return {"id": task_id, "status": "completed"}


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch, service=None):
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[execution_router.get_provider_execution_service] = (
        lambda: service or FakeExecutionService()
    )
    return TestClient(main.app)


def test_execution_requires_api_key_and_worker_header(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        unauthenticated = client.post(
            f"{PREFIX}/task-1/execute",
            json={"repository_path": "/work/repository"},
        )
        missing_worker = client.post(
            f"{PREFIX}/task-1/execute",
            json={"repository_path": "/work/repository"},
            headers={"X-API-Key": "test-key"},
        )
    assert unauthenticated.status_code == 401
    assert missing_worker.status_code == 422


def test_execution_delegates_worker_identity_and_repository(monkeypatch) -> None:
    service = FakeExecutionService()
    with _client(monkeypatch, service) as client:
        response = client.post(
            f"{PREFIX}/task-1/execute",
            json={"repository_path": "/work/repository"},
            headers={"X-API-Key": "test-key", "X-Worker-ID": "worker-1"},
        )
    assert response.status_code == 200
    assert response.json() == {"id": "task-1", "status": "completed"}
    assert service.call == ("task-1", "worker-1", Path("/work/repository"))


def test_execution_not_found_and_unavailable_are_problem_json(monkeypatch) -> None:
    class MissingService:
        def execute(self, task_id, worker_id, repository_path):
            raise ReviewQueueError(404, "review_task.not_found", "Review Task not found")

    class UnavailableService:
        def execute(self, task_id, worker_id, repository_path):
            raise ProviderExecutionError(
                503,
                "execution.provider_unavailable",
                "Provider is not configured",
            )

    headers = {"X-API-Key": "test-key", "X-Worker-ID": "worker-1"}
    with _client(monkeypatch, MissingService()) as client:
        missing = client.post(
            f"{PREFIX}/missing/execute",
            json={"repository_path": "/work/repository"},
            headers=headers,
        )
    with _client(monkeypatch, UnavailableService()) as client:
        unavailable = client.post(
            f"{PREFIX}/task-1/execute",
            json={"repository_path": "/work/repository"},
            headers=headers,
        )
    assert missing.status_code == 404
    assert missing.json()["code"] == "review_task.not_found"
    assert unavailable.status_code == 503
    assert unavailable.json()["code"] == "execution.provider_unavailable"


def test_execution_errors_are_problem_json(monkeypatch) -> None:
    class FailingService:
        def execute(self, task_id, worker_id, repository_path):
            raise ProviderExecutionError(
                409,
                "execution.worker_mismatch",
                "Task belongs to another Worker",
            )

    with _client(monkeypatch, FailingService()) as client:
        response = client.post(
            f"{PREFIX}/task-1/execute",
            json={"repository_path": "/work/repository"},
            headers={"X-API-Key": "test-key", "X-Worker-ID": "worker-2"},
        )
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "execution.worker_mismatch"

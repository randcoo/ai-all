import pytest
from fastapi.testclient import TestClient

import app.core.security as security
import app.main as main
import app.modules.agent_runner.final_finding_publication_router as publication_router
from app.modules.agent_runner.publication_contracts import PublicationError


PREFIX = "/api/agent-runner/v1"
FINDING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d25"
JOB_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d1f"


class FakePublicationService:
    def __init__(self):
        self.call = None

    def publish(self, finding_id, actor, language):
        self.call = ("publish", finding_id, actor, language)
        return {"id": finding_id, "status": "published"}

    def approve_and_publish(self, finding_id, actor, language):
        self.call = ("approve_and_publish", finding_id, actor, language)
        return {"id": finding_id, "status": "published"}

    def publish_batch(self, job_id, actor, language):
        self.call = ("publish_batch", job_id, actor, language)
        return {"claimed": 1, "published": 1, "failed": 0}

    def retry_failed(self, job_id, actor, language):
        self.call = ("retry_failed", job_id, actor, language)
        return {"retried": 1}

    def request_changes(self, job_id, actor, language):
        self.call = ("request_changes", job_id, actor, language)
        return {"id": 1, "event": "COMMENT", "fallback": "self_authored_comment"}

    def status(self, finding_id):
        return {"id": finding_id, "status": "published", "attempts": []}


@pytest.fixture(autouse=True)
def clear_overrides():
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
    monkeypatch.setenv("BOOTSTRAP_USER_ID", "user-1")
    main.app.dependency_overrides[publication_router.get_publication_service] = lambda: service or FakePublicationService()
    return TestClient(main.app)


def test_publication_requires_api_key(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(f"{PREFIX}/final-findings/{FINDING_ID}/publish", json={"language": "en"})
    assert response.status_code == 401


def test_single_and_batch_publication_delegate_trusted_actor(monkeypatch) -> None:
    service = FakePublicationService()
    with _client(monkeypatch, service) as client:
        single = client.post(
            f"{PREFIX}/final-findings/{FINDING_ID}/publish",
            json={"language": "zh"},
            headers={"X-API-Key": "test-key"},
        )
        batch = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/publish",
            json={"language": "ko"},
            headers={"X-API-Key": "test-key"},
        )
    assert single.status_code == 200 and batch.status_code == 200
    assert service.call == ("publish_batch", JOB_ID, "user-1", "ko")


def test_invalid_language_is_problem_json(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(
            f"{PREFIX}/final-findings/{FINDING_ID}/publish",
            json={"language": "fr"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "request.invalid"


def test_publication_conflict_is_problem_json(monkeypatch) -> None:
    class FailingService(FakePublicationService):
        def publish(self, *args):
            raise PublicationError(409, "publication.not_approved", "Finding is not approved")

    with _client(monkeypatch, FailingService()) as client:
        response = client.post(
            f"{PREFIX}/final-findings/{FINDING_ID}/publish",
            json={"language": "en"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 409
    assert response.json()["code"] == "publication.not_approved"


def test_publication_routes_are_in_openapi(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        schema = client.get("/openapi.json").json()
    assert f"{PREFIX}/final-findings/{{finding_id}}/publish" in schema["paths"]
    assert f"{PREFIX}/review-jobs/{{job_id}}/request-changes" in schema["paths"]
    assert f"{PREFIX}/review-jobs/{{job_id}}/retry-failed" in schema["paths"]

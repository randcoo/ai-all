from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.core.security as security
import app.main as main
import app.modules.agent_runner.synthesis_router as synthesis_router
from app.modules.agent_runner.final_findings import FinalFindingError
from app.modules.agent_runner.synthesis_service import SynthesisError


PREFIX = "/api/agent-runner/v1"
JOB_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d1f"
MODEL_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d22"
PROMPT_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d30"
FINDING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d25"
MISSING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d99"


class FakeSynthesisService:
    def __init__(self):
        self.call = None

    def synthesize(self, job_id, model_profile_id, prompt_version_id, repository_path):
        self.call = (job_id, model_profile_id, prompt_version_id, repository_path)
        return {"id": "run-1", "job_id": job_id, "status": "succeeded"}

    def list_runs(self, job_id):
        return [{"id": "run-1", "job_id": job_id, "status": "succeeded"}]

    def get_run(self, run_id):
        return {"id": run_id, "status": "succeeded"}

    def enable_manual_fallback(self, job_id, actor):
        return {"id": job_id, "manual_synthesis": True, "synthesis_status": "manual"}


class FakeFinalFindingService:
    def __init__(self):
        self.call = None

    def list(self, job_id):
        return [{"id": "finding-1", "job_id": job_id, "status": "pending", "etag": '"v1"'}]

    def get(self, finding_id):
        return {"id": finding_id, "status": "pending", "etag": '"v1"'}

    def update(self, finding_id, actor, changes, if_match):
        self.call = (finding_id, actor, changes, if_match)
        return {"id": finding_id, "status": "pending", "etag": '"v2"'}

    def decide(self, finding_id, actor, decision, reviewer_note, if_match):
        self.call = (finding_id, actor, decision, reviewer_note, if_match)
        return {"id": finding_id, "status": "approved", "etag": '"v2"'}

    def create_manual(self, job_id, actor, payload):
        self.call = (job_id, actor, payload)
        return {"id": "manual-1", "source_type": "manual", "status": "pending"}


@pytest.fixture(autouse=True)
def clear_overrides():
    yield
    main.app.dependency_overrides.clear()


def _client(monkeypatch, synthesis=None, findings=None):
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    monkeypatch.setenv("BOOTSTRAP_USER_ID", "user-1")
    main.app.dependency_overrides[synthesis_router.get_synthesis_service] = lambda: synthesis or FakeSynthesisService()
    main.app.dependency_overrides[synthesis_router.get_final_finding_service] = lambda: findings or FakeFinalFindingService()
    return TestClient(main.app)


def test_synthesis_requires_api_key(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/synthesis",
            json={"model_profile_id": MODEL_ID, "prompt_version_id": PROMPT_ID, "repository_path": "/work/repo"},
        )
    assert response.status_code == 401


def test_synthesis_delegates_pinned_configuration(monkeypatch) -> None:
    service = FakeSynthesisService()
    with _client(monkeypatch, synthesis=service) as client:
        response = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/synthesis",
            json={"model_profile_id": MODEL_ID, "prompt_version_id": PROMPT_ID, "repository_path": "/work/repo"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"
    assert service.call == (JOB_ID, MODEL_ID, PROMPT_ID, Path("/work/repo"))


def test_final_finding_update_requires_if_match(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.patch(
            f"{PREFIX}/final-findings/{FINDING_ID}",
            json={"title": "Updated"},
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "request.invalid"


def test_final_finding_decision_returns_etag(monkeypatch) -> None:
    service = FakeFinalFindingService()
    with _client(monkeypatch, findings=service) as client:
        response = client.post(
            f"{PREFIX}/final-findings/{FINDING_ID}/decision",
            json={"decision": "approved", "reviewer_note": "Confirmed"},
            headers={"X-API-Key": "test-key", "If-Match": '"v1"'},
        )
    assert response.status_code == 200
    assert response.headers["etag"] == '"v2"'
    assert service.call == (FINDING_ID, "user-1", "approved", "Confirmed", '"v1"')


def test_manual_finding_rejects_invalid_evidence_before_service(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        response = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/final-findings",
            json={
                "severity": "p1", "issue_type": "correctness", "title": "Manual",
                "path": "a.py", "line": 1, "side": "right", "body": "Body",
                "suggestion": "Fix", "source_finding_ids": [],
                "evidence": [{
                    "excerpt_id": MISSING_ID, "path": "/etc/passwd",
                    "start_line": 2, "end_line": 1, "explanation": "Invalid",
                }],
            },
            headers={"X-API-Key": "test-key"},
        )
    assert response.status_code == 422
    assert response.json()["code"] == "request.invalid"


def test_synthesis_openapi_and_invalid_ids_are_problem_json(monkeypatch) -> None:
    with _client(monkeypatch) as client:
        schema = client.get("/openapi.json").json()
        invalid = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/synthesis",
            json={"model_profile_id": "not-a-uuid", "prompt_version_id": PROMPT_ID, "repository_path": "/work/repo"},
            headers={"X-API-Key": "test-key"},
        )
    assert f"{PREFIX}/review-jobs/{{job_id}}/synthesis" in schema["paths"]
    assert f"{PREFIX}/final-findings/{{finding_id}}/decision" in schema["paths"]
    assert invalid.status_code == 422
    assert invalid.headers["content-type"].startswith("application/problem+json")
    assert invalid.json()["code"] == "request.invalid"


def test_synthesis_errors_are_problem_json(monkeypatch) -> None:
    class FailingService(FakeSynthesisService):
        def synthesize(self, *args):
            raise SynthesisError(409, "synthesis.already_running", "A Run is already active")

    class FailingFindingService(FakeFinalFindingService):
        def get(self, finding_id):
            raise FinalFindingError(404, "final_finding.not_found", "Final Finding not found")

    with _client(monkeypatch, FailingService(), FailingFindingService()) as client:
        conflict = client.post(
            f"{PREFIX}/review-jobs/{JOB_ID}/synthesis",
            json={"model_profile_id": MODEL_ID, "prompt_version_id": PROMPT_ID, "repository_path": "/work/repo"},
            headers={"X-API-Key": "test-key"},
        )
        missing = client.get(f"{PREFIX}/final-findings/{MISSING_ID}", headers={"X-API-Key": "test-key"})
    assert conflict.status_code == 409
    assert conflict.headers["content-type"].startswith("application/problem+json")
    assert conflict.json()["code"] == "synthesis.already_running"
    assert missing.status_code == 404
    assert missing.json()["code"] == "final_finding.not_found"

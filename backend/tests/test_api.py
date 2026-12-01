import hashlib
import hmac
import json

from fastapi.testclient import TestClient

import app.main as main
import app.core.security as security
import app.modules.agent_runner.router as router
import app.modules.agent_runner.review_queue_router as queue_router

API_PREFIX = "/api/agent-runner/v1"


def _disable_workers(monkeypatch) -> None:
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)


def test_healthz(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_swagger_ui_and_openapi_are_available(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        docs = client.get("/docs")
        openapi = client.get("/openapi.json")

    assert docs.status_code == 200
    assert "swagger" in docs.text.lower()
    assert openapi.status_code == 200
    assert f"{API_PREFIX}/reviews" in openapi.json()["paths"]


def test_create_review_requires_api_key(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/reviews",
            json={"repository": "openai/codex", "pr_number": 7825},
        )

    assert response.status_code == 401


def test_create_review_enqueues_job(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    captured = {}

    def fake_enqueue(payload, key):
        captured["key"] = key
        return "job-id"

    monkeypatch.setattr(router, "enqueue_review", fake_enqueue)

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/reviews",
            headers={"X-API-Key": "test-key", "Idempotency-Key": "request-1"},
            json={"repository": "openai/codex", "pr_number": 7825},
        )

    assert response.status_code == 202
    assert response.json()["id"] == "job-id"
    assert response.json()["status"] == "queued"
    assert captured["key"] == "request-1"


def test_read_review_returns_record(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "get_job",
        lambda job_id: {"id": job_id, "status": "completed", "result": "ok"},
    )
    job_id = "12345678-1234-1234-1234-123456789abc"

    with TestClient(main.app) as client:
        response = client.get(
            f"{API_PREFIX}/reviews/{job_id}",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 200
    assert response.json()["result"] == "ok"


def test_admin_lists_jobs(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "list_jobs", lambda: [{"id": "job-1"}])

    with TestClient(main.app) as client:
        response = client.get(
            f"{API_PREFIX}/admin/jobs",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 200
    assert response.json() == {"jobs": [{"id": "job-1"}]}


def test_admin_worker_status_reports_capacity_and_queue(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    class QueueService:
        def list_workers(self):
            return {
                "configured": 2,
                "alive": 2,
                "idle": 1,
                "busy": 1,
                "queued_jobs": 1,
                "running_jobs": 1,
                "workers": [],
            }

    main.app.dependency_overrides[queue_router.get_review_queue_service] = QueueService
    try:
        with TestClient(main.app) as client:
            response = client.get(
                f"{API_PREFIX}/admin/workers",
                headers={"X-API-Key": "test-key"},
            )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["configured"] == 2
    assert response.json()["busy"] == 1
    assert response.json()["queued_jobs"] == 1
    assert response.json()["running_jobs"] == 1


def test_admin_poll_requires_api_key(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        response = client.post(f"{API_PREFIX}/admin/poll")

    assert response.status_code == 401


def test_admin_poll_returns_repository_results(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "poll_configured_repositories",
        lambda: [{"repository": "randcoo/ai-factory", "status": "polled", "queued": 1}],
    )

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/poll",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 200
    assert response.json()["results"][0]["queued"] == 1


def test_admin_poll_reports_missing_configuration(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "poll_configured_repositories", lambda: [])

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/poll",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 409


def test_admin_returns_job_detail_with_findings(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "get_job_detail",
        lambda job_id: {"id": job_id, "findings": []},
    )

    with TestClient(main.app) as client:
        response = client.get(
            f"{API_PREFIX}/admin/jobs/job-1",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 200
    assert response.json()["findings"] == []


def test_admin_approves_finding(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "set_finding_decision",
        lambda finding_id, decision, reviewer_note: {
            "id": finding_id,
            "status": decision,
            "reviewer_note": reviewer_note,
        },
    )

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/findings/finding-1/decision",
            headers={"X-API-Key": "test-key"},
            json={"decision": "approved", "reviewer_note": "looks valid"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_admin_publishes_approved_findings(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "publish_approved_findings",
        lambda job_id, language: {"claimed": 1, "published": 1, "failed": 0},
    )

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/jobs/job-1/publish",
            headers={"X-API-Key": "test-key"},
            json={"language": "zh"},
        )

    assert response.status_code == 200
    assert response.json()["published"] == 1


def test_admin_publishes_single_finding(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "approve_and_publish_finding",
        lambda finding_id, language: {"claimed": 1, "published": 1, "failed": 0},
    )

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/findings/finding-1/publish",
            headers={"X-API-Key": "test-key"},
            json={"language": "ko"},
        )

    assert response.status_code == 200
    assert response.json()["published"] == 1


def test_admin_requests_changes(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        router,
        "request_changes",
        lambda job_id, language: {"id": 10, "html_url": "https://github.com/review/10"},
    )

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/admin/jobs/job-1/request-changes",
            headers={"X-API-Key": "test-key"},
            json={"language": "en"},
        )

    assert response.status_code == 200
    assert response.json()["id"] == 10


def _webhook_headers(body: bytes, secret: str = "webhook-secret") -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-GitHub-Delivery": "delivery-1",
        "X-GitHub-Event": "pull_request",
        "X-Hub-Signature-256": f"sha256={digest}",
    }


def _pull_request_payload(action: str = "opened") -> dict:
    return {
        "action": action,
        "repository": {"full_name": "openai/codex"},
        "pull_request": {
            "number": 7825,
            "base": {"ref": "main"},
            "head": {"sha": "a" * 40},
        },
    }


def test_github_webhook_enqueues_opened_pull_request(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    captured = {}

    def fake_enqueue(payload, key):
        captured["payload"] = payload
        captured["key"] = key
        return "job-id"

    monkeypatch.setattr(router, "enqueue_review", fake_enqueue)
    body = json.dumps(_pull_request_payload()).encode()

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 202
    assert response.json()["job_id"] == "job-id"
    assert captured["key"] == "github:delivery-1"
    assert captured["payload"].repository == "openai/codex"
    assert captured["payload"].pr_number == 7825
    assert captured["payload"].base_branch == "main"
    assert captured["payload"].head_sha == "a" * 40
    assert captured["payload"].source == "github_webhook"
    assert captured["payload"].comment_enabled is False


def test_github_webhook_handles_synchronize_event(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    captured = {}

    def fake_enqueue(payload, key):
        captured["payload"] = payload
        return "job-id"

    monkeypatch.setattr(router, "enqueue_review", fake_enqueue)
    body = json.dumps(_pull_request_payload("synchronize")).encode()

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 202
    assert captured["payload"].head_sha == "a" * 40


def test_github_webhook_ignores_unrelated_action(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setattr(
        router,
        "enqueue_review",
        lambda payload, key: (_ for _ in ()).throw(AssertionError("must not enqueue")),
    )
    body = json.dumps(_pull_request_payload("closed")).encode()

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_github_webhook_ignores_non_pull_request_event(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = b"{}"
    headers = _webhook_headers(body)
    headers["X-GitHub-Event"] = "push"

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_github_webhook_accepts_ping(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = b'{"zen":"Keep it logically awesome."}'
    headers = _webhook_headers(body)
    headers["X-GitHub-Event"] = "ping"

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_github_webhook_rejects_invalid_signature(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = json.dumps(_pull_request_payload()).encode()
    headers = _webhook_headers(body, secret="wrong-secret")

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 401


def test_github_webhook_requires_configured_secret(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(router, "GITHUB_WEBHOOK_SECRET", "")
    body = json.dumps(_pull_request_payload()).encode()

    with TestClient(main.app) as client:
        response = client.post(
            f"{API_PREFIX}/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 503

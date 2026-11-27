import hashlib
import hmac
import json

from fastapi.testclient import TestClient

import app.main as main


def _disable_workers(monkeypatch) -> None:
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)


def test_healthz(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_review_requires_api_key(monkeypatch) -> None:
    _disable_workers(monkeypatch)

    with TestClient(main.app) as client:
        response = client.post(
            "/v1/reviews",
            json={"repository": "openai/codex", "pr_number": 7825},
        )

    assert response.status_code == 401


def test_create_review_enqueues_job(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "enqueue_review", lambda payload, key: "job-id")

    with TestClient(main.app) as client:
        response = client.post(
            "/v1/reviews",
            headers={"X-API-Key": "test-key", "Idempotency-Key": "request-1"},
            json={"repository": "openai/codex", "pr_number": 7825},
        )

    assert response.status_code == 202
    assert response.json()["id"] == "job-id"
    assert response.json()["status"] == "queued"


def test_read_review_returns_record(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(
        main,
        "get_job",
        lambda job_id: {"id": job_id, "status": "completed", "result": "ok"},
    )
    job_id = "12345678-1234-1234-1234-123456789abc"

    with TestClient(main.app) as client:
        response = client.get(
            f"/v1/reviews/{job_id}",
            headers={"X-API-Key": "test-key"},
        )

    assert response.status_code == 200
    assert response.json()["result"] == "ok"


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
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    captured = {}

    def fake_enqueue(payload, key):
        captured["payload"] = payload
        captured["key"] = key
        return "job-id"

    monkeypatch.setattr(main, "enqueue_review", fake_enqueue)
    body = json.dumps(_pull_request_payload()).encode()

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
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
    assert captured["payload"].comment_enabled is True


def test_github_webhook_handles_synchronize_event(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    captured = {}

    def fake_enqueue(payload, key):
        captured["payload"] = payload
        return "job-id"

    monkeypatch.setattr(main, "enqueue_review", fake_enqueue)
    body = json.dumps(_pull_request_payload("synchronize")).encode()

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 202
    assert captured["payload"].head_sha == "a" * 40


def test_github_webhook_ignores_unrelated_action(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setattr(
        main,
        "enqueue_review",
        lambda payload, key: (_ for _ in ()).throw(AssertionError("must not enqueue")),
    )
    body = json.dumps(_pull_request_payload("closed")).encode()

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_github_webhook_ignores_non_pull_request_event(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = b"{}"
    headers = _webhook_headers(body)
    headers["X-GitHub-Event"] = "push"

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ignored"}


def test_github_webhook_accepts_ping(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = b'{"zen":"Keep it logically awesome."}'
    headers = _webhook_headers(body)
    headers["X-GitHub-Event"] = "ping"

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_github_webhook_rejects_invalid_signature(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "webhook-secret")
    body = json.dumps(_pull_request_payload()).encode()
    headers = _webhook_headers(body, secret="wrong-secret")

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=headers,
        )

    assert response.status_code == 401


def test_github_webhook_requires_configured_secret(monkeypatch) -> None:
    _disable_workers(monkeypatch)
    monkeypatch.setattr(main, "GITHUB_WEBHOOK_SECRET", "")
    body = json.dumps(_pull_request_payload()).encode()

    with TestClient(main.app) as client:
        response = client.post(
            "/webhooks/github",
            content=body,
            headers=_webhook_headers(body),
        )

    assert response.status_code == 503

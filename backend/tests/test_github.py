import hashlib
import hmac
import io
import json
import urllib.error

import pytest

import app.modules.agent_runner.github as github


class _FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(
            {
                "id": 1,
                "html_url": "https://github.com/openai/codex/issues/7825#issuecomment-1",
            }
        ).encode()


def _signature(body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_verify_webhook_signature_accepts_valid_signature() -> None:
    body = b'{"action":"opened"}'

    github.verify_webhook_signature(body, _signature(body, "secret"), "secret")


def test_verify_webhook_signature_rejects_invalid_signature() -> None:
    with pytest.raises(ValueError, match="Invalid webhook signature"):
        github.verify_webhook_signature(b"{}", "sha256=" + "0" * 64, "secret")


def test_verify_webhook_signature_rejects_missing_signature() -> None:
    with pytest.raises(ValueError, match="Missing or invalid"):
        github.verify_webhook_signature(b"{}", None, "secret")


def test_post_pull_request_comment_sends_expected_request(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return _FakeResponse()

    monkeypatch.setattr(github.urllib.request, "urlopen", fake_urlopen)

    url = github.post_pull_request_comment("openai/codex", 7825, "No findings.")

    request = captured["request"]
    assert request.get_method() == "POST"
    assert request.full_url == (
        "https://api.github.com/repos/openai/codex/issues/7825/comments"
    )
    assert request.get_header("Authorization") == "Bearer test-token"
    assert request.get_header("Accept") == "application/vnd.github+json"
    assert captured["timeout"] == 30
    body = json.loads(request.data)
    assert body["body"].startswith("## Codex PR Review\n\nNo findings.")
    assert "<!-- nexa-agent-runner:review -->" in body["body"]
    assert url.endswith("#issuecomment-1")


def test_post_pull_request_comment_truncates_long_result(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return _FakeResponse()

    monkeypatch.setattr(github.urllib.request, "urlopen", fake_urlopen)

    github.post_pull_request_comment("openai/codex", 7825, "x" * 70_000)

    body = json.loads(captured["request"].data)["body"]
    assert len(body) <= 60_000
    assert "_Review truncated._" in body
    assert "<!-- nexa-agent-runner:review -->" in body


def test_post_pull_request_comment_requires_token(monkeypatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)

    with pytest.raises(RuntimeError, match="GITHUB_TOKEN is required"):
        github.post_pull_request_comment("openai/codex", 7825, "No findings.")


def test_post_pull_request_comment_reports_http_errors(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")

    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            403,
            "Forbidden",
            {},
            io.BytesIO(b'{"message":"Resource not accessible"}'),
        )

    monkeypatch.setattr(github.urllib.request, "urlopen", fake_urlopen)

    with pytest.raises(RuntimeError, match="GitHub API returned 403"):
        github.post_pull_request_comment("openai/codex", 7825, "No findings.")


def test_post_pull_request_inline_comment_sends_expected_request(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return _FakeResponse()

    monkeypatch.setattr(github.urllib.request, "urlopen", fake_urlopen)

    result = github.post_pull_request_inline_comment(
        repository="openai/codex",
        pr_number=7825,
        commit_id="a" * 40,
        path="src/auth.py",
        line=42,
        side="RIGHT",
        body="Review body",
    )

    request = captured["request"]
    assert request.full_url == (
        "https://api.github.com/repos/openai/codex/pulls/7825/comments"
    )
    assert request.get_header("Authorization") == "Bearer test-token"
    assert request.headers["User-agent"] == "nexa-agent-runner"
    assert json.loads(request.data) == {
        "body": "Review body",
        "commit_id": "a" * 40,
        "path": "src/auth.py",
        "line": 42,
        "side": "RIGHT",
    }
    assert result["id"] == 1


def test_finding_comment_preserves_marker_when_truncated() -> None:
    finding = {
        "id": "finding-1",
        "severity": "P1",
        "title": "Long finding",
        "path": "src/example.py",
        "line": 42,
        "body": "x" * 70_000,
        "suggestion": "Fix it.",
    }

    comment = github.build_finding_comment(finding)

    assert len(comment) <= 60_000
    assert "_Review truncated._" in comment
    assert comment.endswith("<!-- nexa-agent-runner:finding:finding-1 -->")

import hashlib
import hmac
import json
import subprocess

import pytest

import app.modules.agent_runner.github as github


class _CompletedProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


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


def test_gh_environment_removes_non_github_secrets(monkeypatch) -> None:
    monkeypatch.setenv("API_KEY", "api-key")
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "qoder-token")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")

    env = github._gh_environment()

    assert env["GITHUB_TOKEN"] == "github-token"
    assert "API_KEY" not in env
    assert "QODER_PERSONAL_ACCESS_TOKEN" not in env
    assert "GITHUB_WEBHOOK_SECRET" not in env
    assert env["GH_PROMPT_DISABLED"] == "1"


def test_post_pull_request_comment_uses_gh_cli(monkeypatch) -> None:
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured["endpoint"] = endpoint
        captured["kwargs"] = kwargs
        return 200, {}, json.dumps(
            {"html_url": "https://github.com/openai/codex/issues/7825#issuecomment-1"}
        )

    monkeypatch.setattr(github, "github_api", fake_github_api)

    url = github.post_pull_request_comment("openai/codex", 7825, "No findings.")

    assert captured["endpoint"] == "repos/openai/codex/issues/7825/comments"
    assert captured["kwargs"]["method"] == "POST"
    body = captured["kwargs"]["payload"]["body"]
    assert body.startswith("## Qoder PR Review\n\nNo findings.")
    assert "<!-- nexa-agent-runner:review -->" in body
    assert url.endswith("#issuecomment-1")


def test_post_pull_request_comment_truncates_long_result(monkeypatch) -> None:
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured.update(kwargs)
        return 200, {}, '{"html_url":"https://github.com/comment/1"}'

    monkeypatch.setattr(github, "github_api", fake_github_api)

    github.post_pull_request_comment("openai/codex", 7825, "x" * 70_000)

    body = captured["payload"]["body"]
    assert len(body) <= 60_000
    assert "_Review truncated._" in body
    assert "<!-- nexa-agent-runner:review -->" in body


def test_post_pull_request_inline_comment_uses_gh_cli(monkeypatch) -> None:
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured["endpoint"] = endpoint
        captured["kwargs"] = kwargs
        return 200, {}, json.dumps(
            {"id": 1, "html_url": "https://github.com/openai/codex/pull/7825#comment-1"}
        )

    monkeypatch.setattr(github, "github_api", fake_github_api)

    result = github.post_pull_request_inline_comment(
        repository="openai/codex",
        pr_number=7825,
        commit_id="a" * 40,
        path="src/auth.py",
        line=42,
        side="RIGHT",
        body="Review body",
    )

    assert captured["endpoint"] == "repos/openai/codex/pulls/7825/comments"
    assert captured["kwargs"]["method"] == "POST"
    assert captured["kwargs"]["payload"] == {
        "body": "Review body",
        "commit_id": "a" * 40,
        "path": "src/auth.py",
        "line": 42,
        "side": "RIGHT",
    }
    assert result["id"] == 1


def test_github_api_parses_headers_and_conditional_response(monkeypatch) -> None:
    captured = {}

    def fake_run_gh(args, input_text=None, **kwargs):
        captured["args"] = args
        captured["input"] = input_text
        captured["kwargs"] = kwargs
        return 'HTTP/2.0 200 OK\nETag: "abc"\nX-RateLimit-Remaining: 42\n\n[]'

    monkeypatch.setattr(github, "_run_gh", fake_run_gh)

    status, headers, body = github.github_api(
        "repos/openai/codex/pulls?state=open",
        headers={"If-None-Match": '"old"'},
        include_response=True,
    )

    assert status == 200
    assert headers["etag"] == '"abc"'
    assert headers["x-ratelimit-remaining"] == "42"
    assert body == "[]"
    assert "--include" in captured["args"]
    assert "If-None-Match: \"old\"" in captured["args"]
    assert captured["kwargs"]["allow_http_status"] is True


def test_run_gh_preserves_conditional_http_status(monkeypatch) -> None:
    output = 'HTTP/2.0 304 Not Modified\nETag: "abc"\n\n'
    monkeypatch.setattr(
        github.subprocess,
        "run",
        lambda *args, **kwargs: _CompletedProcess(1, stdout=output, stderr="gh: HTTP 304"),
    )

    assert github._run_gh(["api", "repos/openai/codex"], allow_http_status=True) == output


def test_run_gh_preserves_http_error_status_for_polling(monkeypatch) -> None:
    output = 'HTTP/2.0 403 Forbidden\nX-RateLimit-Remaining: 0\n\n{}'
    monkeypatch.setattr(
        github.subprocess,
        "run",
        lambda *args, **kwargs: _CompletedProcess(1, stdout=output, stderr="gh: HTTP 403"),
    )

    status, headers, body = github.github_api(
        "repos/openai/codex/pulls",
        include_response=True,
    )

    assert status == 403
    assert headers["x-ratelimit-remaining"] == "0"
    assert body == "{}"


def test_run_gh_reports_errors(monkeypatch) -> None:
    monkeypatch.setattr(
        github.subprocess,
        "run",
        lambda *args, **kwargs: _CompletedProcess(1, stderr="authentication failed"),
    )

    with pytest.raises(RuntimeError, match="authentication failed"):
        github._run_gh(["api", "repos/openai/codex"])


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


def test_finding_comment_is_concise_and_localized() -> None:
    finding = {
        "id": "finding-2",
        "severity": "P1",
        "title": "Crash on zero divisor",
        "path": "calculator.py",
        "line": 6,
        "body": "The script crashes.",
        "suggestion": "Handle zero.",
        "translations": {
            "zh": {
                "title": "除数为零时崩溃",
                "body": "脚本崩溃。",
                "suggestion": "处理零值。",
            }
        },
    }

    comment = github.build_finding_comment(finding, "zh")

    assert comment.startswith("🟠 **P1** — 除数为零时崩溃")
    assert "脚本崩溃。" in comment
    assert "**建议**" in comment
    assert "calculator.py" not in comment
    assert "位置" not in comment
    assert comment.endswith("<!-- nexa-agent-runner:finding:finding-2 -->")


def test_finding_comment_rejects_missing_translation() -> None:
    finding = {
        "id": "finding-3",
        "severity": "P2",
        "title": "Issue",
        "body": "Problem.",
        "suggestion": "Fix.",
    }

    with pytest.raises(ValueError, match="ko translation"):
        github.build_finding_comment(finding, "ko")


def test_request_changes_review_uses_github_review_api(monkeypatch) -> None:
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured["endpoint"] = endpoint
        captured["kwargs"] = kwargs
        return 200, {}, json.dumps(
            {"id": 55, "html_url": "https://github.com/openai/codex/pull/7825#review-55"}
        )

    monkeypatch.setattr(github, "github_api", fake_github_api)

    result = github.post_pull_request_review_request_changes(
        "openai/codex",
        7825,
        "a" * 40,
        "## Changes requested",
    )

    assert captured["endpoint"] == "repos/openai/codex/pulls/7825/reviews"
    assert captured["kwargs"]["payload"] == {
        "body": "## Changes requested",
        "commit_id": "a" * 40,
        "event": "REQUEST_CHANGES",
    }
    assert result["id"] == 55


def test_self_authored_pull_request_is_detected(monkeypatch) -> None:
    def fake_github_api(endpoint, **kwargs):
        if endpoint == "user":
            return 200, {}, json.dumps({"login": "randcoo"})
        return 200, {}, json.dumps({"user": {"login": "randcoo"}})

    monkeypatch.setattr(github, "github_api", fake_github_api)

    assert github.is_self_authored_pull_request("randcoo/ai-factory", 1) is True


def test_self_authored_review_body_explains_comment_fallback() -> None:
    body = github.build_self_authored_review_body("## Changes requested", "zh")

    assert "不允许对自己创建的 PR" in body
    assert "普通评论" in body
    assert body.endswith("## Changes requested")


def test_review_api_supports_comment_event_for_self_authored_pr(monkeypatch) -> None:
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured.update(kwargs)
        return 200, {}, json.dumps(
            {"id": 56, "html_url": "https://github.com/openai/codex/pull/7825#review-56"}
        )

    monkeypatch.setattr(github, "github_api", fake_github_api)

    github.post_pull_request_review_request_changes(
        "openai/codex",
        7825,
        "a" * 40,
        "Comment review",
        event="COMMENT",
    )

    assert captured["payload"]["event"] == "COMMENT"

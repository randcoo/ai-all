import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from urllib.parse import quote

_MAX_COMMENT_LENGTH = 60_000


def verify_webhook_signature(
    raw_body: bytes,
    signature: str | None,
    secret: str,
) -> None:
    if not signature or not signature.startswith("sha256="):
        raise ValueError("Missing or invalid X-Hub-Signature-256 header")

    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    provided = signature.removeprefix("sha256=")
    if not hmac.compare_digest(expected, provided):
        raise ValueError("Invalid webhook signature")


def _build_comment_body(result: str) -> str:
    prefix = "## Codex PR Review\n\n"
    suffix = "\n\n<!-- nexa-agent-runner:review -->"
    truncation_notice = "\n\n_Review truncated._"
    available = (
        _MAX_COMMENT_LENGTH - len(prefix) - len(suffix) - len(truncation_notice)
    )
    if len(result) > available:
        result = result[:available] + truncation_notice
    return f"{prefix}{result}{suffix}"


def post_pull_request_comment(
    repository: str,
    pr_number: int,
    result: str,
) -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to post PR comments")

    url = (
        "https://api.github.com/repos/"
        f"{quote(repository, safe='/')}/issues/{pr_number}/comments"
    )
    body = json.dumps(
        {"body": _build_comment_body(result)},
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "nexa-agent-runner",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"GitHub API returned {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API request failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc

    comment_url = payload.get("html_url")
    if not comment_url:
        raise RuntimeError("GitHub API response did not include html_url")
    return comment_url


def build_finding_comment(finding: dict) -> str:
    content = (
        f"### [{finding['severity']}] {finding['title']}\n\n"
        f"**位置**：`{finding['path']}:{finding['line']}`\n"
        f"**等级**：{finding['severity']}\n\n"
        f"**问题**\n{finding['body']}\n\n"
        f"**建议**\n{finding['suggestion']}"
    )
    marker = f"\n\n<!-- nexa-agent-runner:finding:{finding['id']} -->"
    notice = "\n\n_Review truncated._"
    available = _MAX_COMMENT_LENGTH - len(marker)
    if len(content) > available:
        content = content[: available - len(notice)] + notice
    return content + marker


def post_pull_request_inline_comment(
    repository: str,
    pr_number: int,
    commit_id: str,
    path: str,
    line: int,
    side: str,
    body: str,
) -> dict:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required to post PR comments")

    url = (
        "https://api.github.com/repos/"
        f"{quote(repository, safe='/')}/pulls/{pr_number}/comments"
    )
    request_body = json.dumps(
        {
            "body": body,
            "commit_id": commit_id,
            "path": path,
            "line": line,
            "side": side,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=request_body,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "nexa-agent-runner",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"GitHub API returned {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub API request failed: {exc.reason}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc

    if not payload.get("id") or not payload.get("html_url"):
        raise RuntimeError("GitHub API response is missing comment id or html_url")
    return {"id": payload["id"], "html_url": payload["html_url"]}

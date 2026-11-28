import hashlib
import hmac
import json
import os
import subprocess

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


def _gh_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key in (
        "API_KEY",
        "QODER_PERSONAL_ACCESS_TOKEN",
        "GITHUB_WEBHOOK_SECRET",
    ):
        env.pop(key, None)
    env["GH_PROMPT_DISABLED"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _run_gh(
    args: list[str],
    input_text: str | None = None,
    *,
    allow_http_status: bool = False,
) -> str:
    process = subprocess.run(
        ["gh", *args],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=30,
        env=_gh_environment(),
    )
    if process.returncode != 0:
        if allow_http_status and process.stdout.startswith("HTTP/"):
            return process.stdout
        message = (process.stderr or process.stdout).strip()
        raise RuntimeError(f"gh api failed: {message[-2000:]}")
    return process.stdout


def github_api(
    endpoint: str,
    *,
    method: str = "GET",
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    include_response: bool = False,
) -> tuple[int, dict[str, str], str]:
    args = ["api", "--method", method]
    if include_response:
        args.append("--include")
    for name, value in (headers or {}).items():
        args.extend(["--header", f"{name}: {value}"])
    input_text = None
    if payload is not None:
        args.extend(["--input", "-"])
        input_text = json.dumps(payload, ensure_ascii=False)
    args.append(endpoint)
    output = _run_gh(args, input_text, allow_http_status=include_response)
    if not include_response:
        return 200, {}, output

    head, separator, body = output.partition("\n\n")
    if not separator:
        raise RuntimeError("gh api returned malformed response headers")
    lines = head.splitlines()
    status = int(lines[0].split()[1])
    response_headers = {}
    for line in lines[1:]:
        name, _, value = line.partition(":")
        if name:
            response_headers[name.strip().lower()] = value.strip()
    return status, response_headers, body


def _build_comment_body(result: str) -> str:
    prefix = "## Qoder PR Review\n\n"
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
    _, _, output = github_api(
        f"repos/{repository}/issues/{pr_number}/comments",
        method="POST",
        payload={"body": _build_comment_body(result)},
    )
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc
    comment_url = payload.get("html_url")
    if not comment_url:
        raise RuntimeError("GitHub API response did not include html_url")
    return comment_url


_SEVERITY_MARKERS = {
    "P0": "🔴",
    "P1": "🟠",
    "P2": "🟡",
    "P3": "🔵",
}
_SUGGESTION_LABELS = {
    "en": "Suggested fix",
    "zh": "建议",
    "ko": "제안",
}
_TRUNCATION_NOTICES = {
    "en": "_Review truncated._",
    "zh": "_Review 已截断。_",
    "ko": "_리뷰가 잘렸습니다._",
}


def _localized_finding(finding: dict, language: str) -> dict:
    if language == "en":
        return finding
    localized = (finding.get("translations") or {}).get(language)
    if not localized:
        raise ValueError(f"{language} translation is not available for this finding")
    return localized


def build_finding_comment(finding: dict, language: str = "en") -> str:
    localized = _localized_finding(finding, language)
    suggestion_label = _SUGGESTION_LABELS.get(language, _SUGGESTION_LABELS["en"])
    content = (
        f"{_SEVERITY_MARKERS[finding['severity']]} **{finding['severity']}** — "
        f"{localized['title']}\n\n"
        f"{localized['body']}\n\n"
        f"**{suggestion_label}**\n{localized['suggestion']}"
    )
    marker = f"\n\n<!-- nexa-agent-runner:finding:{finding['id']} -->"
    notice = f"\n\n{_TRUNCATION_NOTICES.get(language, _TRUNCATION_NOTICES['en'])}"
    available = _MAX_COMMENT_LENGTH - len(marker)
    if len(content) > available:
        content = content[: available - len(notice)] + notice
    return content + marker


def build_request_changes_body(job_id: str, findings: list[dict], language: str) -> str:
    labels = {"en": "Changes requested", "zh": "需要修改", "ko": "변경 요청"}
    lines = [f"## {labels.get(language, labels['en'])}", ""]
    for finding in findings:
        localized = _localized_finding(finding, language)
        lines.append(
            f"### {_SEVERITY_MARKERS[finding['severity']]} **{finding['severity']}** — "
            f"{localized['title']}"
        )
        lines.append("")
        lines.append(finding.get("reviewer_note") or localized["body"])
        lines.append("")
    marker = f"<!-- nexa-agent-runner:request-changes:{job_id} -->"
    body = "\n".join(lines).strip()
    if len(body) + len(marker) + 2 > _MAX_COMMENT_LENGTH:
        body = body[: _MAX_COMMENT_LENGTH - len(marker) - 2]
    return f"{body}\n\n{marker}"


def post_pull_request_inline_comment(
    repository: str,
    pr_number: int,
    commit_id: str,
    path: str,
    line: int,
    side: str,
    body: str,
) -> dict:
    _, _, output = github_api(
        f"repos/{repository}/pulls/{pr_number}/comments",
        method="POST",
        payload={
            "body": body,
            "commit_id": commit_id,
            "path": path,
            "line": line,
            "side": side,
        },
    )
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc
    if not payload.get("id") or not payload.get("html_url"):
        raise RuntimeError("GitHub API response is missing comment id or html_url")
    return {"id": payload["id"], "html_url": payload["html_url"]}


def is_self_authored_pull_request(repository: str, pr_number: int) -> bool:
    _, _, viewer_output = github_api("user")
    _, _, pull_request_output = github_api(
        f"repos/{repository}/pulls/{pr_number}"
    )
    try:
        viewer = json.loads(viewer_output)["login"]
        author = json.loads(pull_request_output)["user"]["login"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RuntimeError("GitHub API returned invalid user data") from exc
    return viewer == author


def build_self_authored_review_body(body: str, language: str) -> str:
    notices = {
        "en": (
            "> GitHub does not allow requesting changes on your own pull request. "
            "This review is posted as a comment instead."
        ),
        "zh": "> GitHub 不允许对自己创建的 PR 请求修改，本次 Review 将作为普通评论发布。",
        "ko": "> GitHub는 본인이 생성한 PR에 변경을 요청할 수 없어 일반 리뷰 댓글로 게시합니다.",
    }
    return f"{notices.get(language, notices['en'])}\n\n{body}"


def post_pull_request_review_request_changes(
    repository: str,
    pr_number: int,
    commit_id: str,
    body: str,
    event: str = "REQUEST_CHANGES",
) -> dict:
    _, _, output = github_api(
        f"repos/{repository}/pulls/{pr_number}/reviews",
        method="POST",
        payload={
            "body": body,
            "commit_id": commit_id,
            "event": event,
        },
    )
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub API returned invalid JSON") from exc
    if not payload.get("id") or not payload.get("html_url"):
        raise RuntimeError("GitHub API response is missing review id or html_url")
    return {"id": payload["id"], "html_url": payload["html_url"]}

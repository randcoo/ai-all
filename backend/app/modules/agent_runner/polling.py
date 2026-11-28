import json
import logging
import re
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode, urlsplit

from app.core.config import (
    GITHUB_POLL_BACKOFF_SECONDS,
    GITHUB_POLL_INTERVAL_SECONDS,
    GITHUB_POLL_REPOSITORIES,
)
from app.modules.agent_runner.db import (
    get_poll_state,
    get_pr_head,
    replace_pull_request_states,
    update_poll_state,
)
from app.modules.agent_runner.github import github_api
from app.modules.agent_runner.models import ReviewRequest
from app.modules.agent_runner.tasks import enqueue_review

_REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _backoff_until(headers: dict[str, str]) -> datetime:
    now = _now()
    retry_after = headers.get("retry-after")
    if retry_after:
        try:
            return now + timedelta(seconds=int(retry_after))
        except ValueError:
            pass
    reset = headers.get("x-ratelimit-reset")
    if reset:
        try:
            return max(now, datetime.fromtimestamp(int(reset), timezone.utc))
        except (ValueError, OSError, OverflowError):
            pass
    return now + timedelta(seconds=GITHUB_POLL_BACKOFF_SECONDS)


def _load_page_state(state: dict) -> dict:
    try:
        page_state = json.loads(state.get("page_state") or "{}")
    except json.JSONDecodeError:
        return {}
    return page_state if isinstance(page_state, dict) else {}


def _next_page(link: str | None, repository: str, current_page: int) -> tuple[str, int] | None:
    if not link:
        return None
    for target, relations in re.findall(r'<([^>]+)>\s*;\s*rel="?([^";,]+)"?', link):
        if "next" not in relations.split():
            continue
        parsed = urlsplit(target)
        try:
            valid_port = parsed.port in {None, 443}
        except ValueError:
            valid_port = False
        if (
            parsed.scheme != "https"
            or parsed.hostname != "api.github.com"
            or not valid_port
            or parsed.path != f"/repos/{repository}/pulls"
        ):
            raise RuntimeError("GitHub polling returned an invalid next-page URL")
        page_values = parse_qs(parsed.query).get("page", [])
        try:
            next_page = int(page_values[-1])
        except (IndexError, ValueError) as exc:
            raise RuntimeError("GitHub polling returned an invalid next page") from exc
        if next_page <= current_page:
            raise RuntimeError("GitHub polling returned a non-increasing next page")
        return target, next_page
    return None


def _parse_pull_requests(body: str) -> list[dict]:
    try:
        pull_requests = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("GitHub polling returned invalid JSON") from exc
    if not isinstance(pull_requests, list):
        raise RuntimeError("GitHub polling response must be a list")

    normalized = []
    for pull_request in pull_requests:
        if not isinstance(pull_request, dict):
            continue
        number = pull_request.get("number")
        head = pull_request.get("head")
        base = pull_request.get("base")
        if (
            not isinstance(number, int)
            or isinstance(number, bool)
            or not isinstance(head, dict)
            or not isinstance(base, dict)
        ):
            continue
        head_sha = head.get("sha")
        base_branch = base.get("ref")
        if not isinstance(head_sha, str) or not isinstance(base_branch, str):
            continue
        normalized.append(
            {
                "number": number,
                "head_sha": head_sha,
                "base_branch": base_branch,
            }
        )
    return normalized


def poll_repository(repository: str) -> dict:
    if not _REPOSITORY_PATTERN.fullmatch(repository):
        raise ValueError("repository must be an owner/repo slug")
    if any(part in {".", ".."} for part in repository.split("/")):
        raise ValueError("repository must be an owner/repo slug")

    state = get_poll_state(repository) or {}
    now = _now()
    backoff_until = _parse_time(state.get("backoff_until"))
    if backoff_until and backoff_until > now:
        return {"repository": repository, "status": "backing_off"}

    previous_pages = _load_page_state(state)
    if not previous_pages and state.get("etag"):
        previous_pages = {"1": {"etag": state["etag"]}}

    query = urlencode(
        {
            "state": "open",
            "sort": "updated",
            "direction": "desc",
            "per_page": 100,
        }
    )
    endpoint = f"repos/{repository}/pulls?{query}"
    page = 1
    predecessor_page = None
    page_state = {}
    pull_requests = []
    remaining = 0
    saw_200 = False

    while True:
        previous_page = previous_pages.get(str(page), {})
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if previous_page.get("etag") and "pull_requests" in previous_page:
            headers["If-None-Match"] = previous_page["etag"]

        status, response_headers, body = github_api(
            endpoint,
            headers=headers,
            include_response=True,
        )
        try:
            remaining = int(response_headers.get("x-ratelimit-remaining", "0"))
        except ValueError:
            remaining = 0
        if status in {403, 429} and (
            remaining == 0 or response_headers.get("retry-after")
        ):
            until = _backoff_until(response_headers)
            update_poll_state(
                repository,
                last_polled_at=_iso(_now()),
                backoff_until=_iso(until),
                last_status=status,
            )
            return {"repository": repository, "status": "rate_limited", "queued": 0}
        if status >= 400:
            fields = {"last_polled_at": _iso(_now()), "last_status": status}
            if status >= 500:
                fields["backoff_until"] = _iso(
                    _now() + timedelta(seconds=GITHUB_POLL_BACKOFF_SECONDS)
                )
            update_poll_state(repository, **fields)
            raise RuntimeError(f"GitHub polling returned HTTP {status}")

        if status == 304:
            if "pull_requests" not in previous_page:
                raise RuntimeError("GitHub polling returned 304 without a saved page")
            current_pull_requests = previous_page["pull_requests"]
            next_endpoint = previous_page.get("next_endpoint")
            next_page = previous_page.get("next_page")
        else:
            saw_200 = True
            current_pull_requests = _parse_pull_requests(body)
            next_link = _next_page(response_headers.get("link"), repository, page)
            if next_link is None:
                next_endpoint = None
                next_page = None
            else:
                next_endpoint, next_page = next_link

        if current_pull_requests:
            page_state[str(page)] = {
                "etag": (
                    response_headers.get("etag")
                    if status == 200
                    else previous_page.get("etag")
                ),
                "pull_requests": current_pull_requests,
                "next_endpoint": next_endpoint,
                "next_page": next_page,
            }
        else:
            next_endpoint = None
            next_page = None
            if page == 1:
                page_state["1"] = {
                    "etag": (
                        response_headers.get("etag")
                        if status == 200
                        else previous_page.get("etag")
                    ),
                    "pull_requests": [],
                    "next_endpoint": None,
                    "next_page": None,
                }
            else:
                if predecessor_page is None or str(predecessor_page) not in page_state:
                    raise RuntimeError("GitHub polling returned an orphaned empty page")
                page_state[str(predecessor_page)]["next_endpoint"] = None
                page_state[str(predecessor_page)]["next_page"] = None

        pull_requests.extend(current_pull_requests)
        if next_endpoint is None:
            break
        predecessor_page = page
        endpoint = next_endpoint
        page = next_page

    queued = 0
    states = []
    seen_numbers = set()
    for pull_request in pull_requests:
        number = pull_request["number"]
        if number in seen_numbers:
            continue
        seen_numbers.add(number)
        head_sha = pull_request["head_sha"]
        states.append((number, head_sha))
        if get_pr_head(repository, number) == head_sha:
            continue
        payload = ReviewRequest(
            repository=repository,
            pr_number=number,
            base_branch=pull_request["base_branch"],
            head_sha=head_sha,
            source="github_poll",
            comment_enabled=False,
        )
        enqueue_review(
            payload,
            f"github-poll:{repository}:{number}:{head_sha}",
        )
        queued += 1

    replace_pull_request_states(repository, states)
    last_status = 200 if saw_200 else 304
    update_poll_state(
        repository,
        etag=page_state.get("1", {}).get("etag"),
        page_state=json.dumps(page_state, separators=(",", ":")),
        last_polled_at=_iso(_now()),
        backoff_until=None,
        last_status=last_status,
    )
    if last_status == 304:
        return {"repository": repository, "status": "unchanged", "queued": 0}
    return {
        "repository": repository,
        "status": "polled",
        "queued": queued,
        "open_pull_requests": len(states),
        "rate_limit_remaining": remaining,
    }


def poll_configured_repositories() -> list[dict]:
    return [poll_repository(repository) for repository in GITHUB_POLL_REPOSITORIES]


def poller_loop(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        for repository in GITHUB_POLL_REPOSITORIES:
            if stop_event.is_set():
                return
            try:
                logging.info("GitHub poll: %s", poll_repository(repository))
            except Exception:
                logging.exception("GitHub polling failed for %s", repository)
        stop_event.wait(GITHUB_POLL_INTERVAL_SECONDS)


def start_poller() -> tuple[threading.Event, threading.Thread]:
    stop_event = threading.Event()
    thread = threading.Thread(
        target=poller_loop,
        args=(stop_event,),
        name="github-pr-poller",
        daemon=True,
    )
    thread.start()
    return stop_event, thread


def stop_poller(stop_event: threading.Event, thread: threading.Thread) -> None:
    stop_event.set()
    thread.join(timeout=35)

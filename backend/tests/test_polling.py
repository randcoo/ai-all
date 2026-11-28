import json
from datetime import datetime, timedelta, timezone

import pytest

import app.modules.agent_runner.db as db
import app.modules.agent_runner.polling as polling

REPOSITORY = "randcoo/ai-factory"


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "SQLITE_PATH", str(tmp_path / "nexa.db"))
    monkeypatch.setattr(db, "API_KEY", "test-key")
    db.init_db()


def _pull_request(head_sha: str, number: int = 1) -> dict:
    return {
        "number": number,
        "head": {"sha": head_sha},
        "base": {"ref": "main"},
    }


def _response(
    pull_requests: list[dict],
    etag: str = '"v1"',
    link: str | None = None,
) -> tuple:
    headers = {"etag": etag, "x-ratelimit-remaining": "4999"}
    if link:
        headers["link"] = link
    return 200, headers, json.dumps(pull_requests)


def test_poll_enqueues_only_new_or_changed_head(database, monkeypatch) -> None:
    responses = iter(
        [
            _response([_pull_request("a" * 40)]),
            _response([_pull_request("a" * 40)], etag='"v2"'),
            _response([_pull_request("b" * 40)], etag='"v3"'),
        ]
    )
    monkeypatch.setattr(polling, "github_api", lambda *args, **kwargs: next(responses))

    assert polling.poll_repository(REPOSITORY)["queued"] == 1
    assert polling.poll_repository(REPOSITORY)["queued"] == 0
    assert polling.poll_repository(REPOSITORY)["queued"] == 1

    jobs = db.list_jobs()
    assert len(jobs) == 2
    assert {job["request"]["head_sha"] for job in jobs} == {"a" * 40, "b" * 40}
    assert all(job["request"]["source"] == "github_poll" for job in jobs)
    assert all(job["request"]["comment_enabled"] is False for job in jobs)
    assert db.get_poll_state(REPOSITORY)["etag"] == '"v3"'


def test_poll_sends_etag_and_handles_304(database, monkeypatch) -> None:
    saved_page = {
        "1": {
            "etag": '"cached"',
            "pull_requests": [],
            "next_endpoint": None,
            "next_page": None,
        }
    }
    db.update_poll_state(
        REPOSITORY,
        etag='"cached"',
        page_state=json.dumps(saved_page),
    )
    captured = {}

    def fake_github_api(endpoint, **kwargs):
        captured.update(kwargs)
        return 304, {"x-ratelimit-remaining": "4998"}, ""

    monkeypatch.setattr(polling, "github_api", fake_github_api)

    result = polling.poll_repository(REPOSITORY)

    assert result["status"] == "unchanged"
    assert captured["headers"]["If-None-Match"] == '"cached"'
    assert db.get_poll_state(REPOSITORY)["last_status"] == 304


def test_poll_follows_all_pages_and_reuses_per_page_etags(database, monkeypatch) -> None:
    pull_requests = [_pull_request(f"{number:040x}", number) for number in range(1, 102)]
    next_page = (
        f"https://api.github.com/repos/{REPOSITORY}/pulls"
        "?state=open&sort=updated&direction=desc&per_page=100&page=2"
    )
    responses = iter(
        [
            _response(pull_requests[:100], etag='"page-1"', link=f'<{next_page}>; rel="next"'),
            _response(pull_requests[100:], etag='"page-2"'),
            (304, {"x-ratelimit-remaining": "4998"}, ""),
            (304, {"x-ratelimit-remaining": "4998"}, ""),
            (304, {"x-ratelimit-remaining": "4998"}, ""),
            _response([_pull_request("b" * 40, 101)], etag='"page-2-new"'),
        ]
    )
    calls = []

    def fake_github_api(endpoint, **kwargs):
        calls.append({"endpoint": endpoint, **kwargs})
        return next(responses)

    monkeypatch.setattr(polling, "github_api", fake_github_api)

    first = polling.poll_repository(REPOSITORY)
    second = polling.poll_repository(REPOSITORY)
    third = polling.poll_repository(REPOSITORY)

    assert first["queued"] == 101
    assert first["open_pull_requests"] == 101
    assert second["status"] == "unchanged"
    assert third["status"] == "polled"
    assert third["queued"] == 1
    assert len(db.list_jobs(limit=200)) == 102
    assert "per_page=100" in calls[0]["endpoint"]
    assert "page=2" in calls[1]["endpoint"]
    assert calls[2]["headers"]["If-None-Match"] == '"page-1"'
    assert calls[3]["headers"]["If-None-Match"] == '"page-2"'
    assert calls[4]["headers"]["If-None-Match"] == '"page-1"'
    assert calls[5]["headers"]["If-None-Match"] == '"page-2"'
    state = db.get_poll_state(REPOSITORY)
    assert state["etag"] == '"page-1"'
    assert set(json.loads(state["page_state"])) == {"1", "2"}
    assert db.get_pr_head(REPOSITORY, 101) == "b" * 40


def test_poll_prunes_cached_empty_trailing_page(database, monkeypatch) -> None:
    page_2 = (
        f"https://api.github.com/repos/{REPOSITORY}/pulls"
        "?state=open&sort=updated&direction=desc&per_page=100&page=2"
    )
    page_3 = (
        f"https://api.github.com/repos/{REPOSITORY}/pulls"
        "?state=open&sort=updated&direction=desc&per_page=100&page=3"
    )
    saved_state = {
        "1": {
            "etag": '"page-1"',
            "pull_requests": [
                {"number": 1, "head_sha": "a" * 40, "base_branch": "main"}
            ],
            "next_endpoint": page_2,
            "next_page": 2,
        },
        "2": {
            "etag": '"page-2"',
            "pull_requests": [
                {"number": 2, "head_sha": "b" * 40, "base_branch": "main"}
            ],
            "next_endpoint": page_3,
            "next_page": 3,
        },
        "3": {
            "etag": '"page-3-empty"',
            "pull_requests": [],
            "next_endpoint": None,
            "next_page": None,
        },
    }
    db.update_poll_state(
        REPOSITORY,
        etag='"page-1"',
        page_state=json.dumps(saved_state),
    )
    db.replace_pull_request_states(
        REPOSITORY,
        [(1, "a" * 40), (2, "b" * 40)],
    )
    responses = iter(
        [
            (304, {"x-ratelimit-remaining": "4997"}, ""),
            (304, {"x-ratelimit-remaining": "4997"}, ""),
            (304, {"x-ratelimit-remaining": "4997"}, ""),
            (304, {"x-ratelimit-remaining": "4996"}, ""),
            (304, {"x-ratelimit-remaining": "4996"}, ""),
        ]
    )
    calls = []

    def fake_github_api(endpoint, **kwargs):
        calls.append(endpoint)
        return next(responses)

    monkeypatch.setattr(polling, "github_api", fake_github_api)

    assert polling.poll_repository(REPOSITORY)["status"] == "unchanged"
    state = json.loads(db.get_poll_state(REPOSITORY)["page_state"])
    assert set(state) == {"1", "2"}
    assert state["2"]["next_endpoint"] is None
    assert state["2"]["next_page"] is None

    assert polling.poll_repository(REPOSITORY)["status"] == "unchanged"
    assert len(calls) == 5
    assert sum("page=3" in endpoint for endpoint in calls) == 1
    assert db.list_jobs() == []
    assert db.get_pr_head(REPOSITORY, 2) == "b" * 40


def test_poll_does_not_commit_partial_snapshot_on_later_page_error(
    database,
    monkeypatch,
) -> None:
    old_state = {
        "1": {
            "etag": '"old"',
            "pull_requests": [
                {"number": 1, "head_sha": "a" * 40, "base_branch": "main"}
            ],
            "next_endpoint": None,
            "next_page": None,
        }
    }
    db.replace_pull_request_states(REPOSITORY, [(1, "a" * 40)])
    db.update_poll_state(
        REPOSITORY,
        etag='"old"',
        page_state=json.dumps(old_state),
    )
    next_page = (
        f"https://api.github.com/repos/{REPOSITORY}/pulls"
        "?state=open&sort=updated&direction=desc&per_page=100&page=2"
    )
    responses = iter(
        [
            _response([_pull_request("b" * 40)], etag='"new"', link=f'<{next_page}>; rel="next"'),
            (503, {"x-ratelimit-remaining": "10"}, "{}"),
        ]
    )
    monkeypatch.setattr(polling, "github_api", lambda *args, **kwargs: next(responses))

    with pytest.raises(RuntimeError, match="HTTP 503"):
        polling.poll_repository(REPOSITORY)

    assert db.list_jobs() == []
    assert db.get_pr_head(REPOSITORY, 1) == "a" * 40
    state = db.get_poll_state(REPOSITORY)
    assert state["etag"] == '"old"'
    assert json.loads(state["page_state"]) == old_state


def test_poll_rejects_untrusted_next_page_url(database, monkeypatch) -> None:
    monkeypatch.setattr(
        polling,
        "github_api",
        lambda *args, **kwargs: _response(
            [],
            link='<https://example.com/repos/other/pulls?page=2>; rel="next"',
        ),
    )

    with pytest.raises(RuntimeError, match="invalid next-page URL"):
        polling.poll_repository(REPOSITORY)

    assert db.list_jobs() == []


def test_poll_primary_rate_limit_uses_reset_and_skips_request(database, monkeypatch) -> None:
    reset = datetime.now(timezone.utc) + timedelta(minutes=5)
    db.update_poll_state(
        REPOSITORY,
        backoff_until=(datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat(),
    )
    monkeypatch.setattr(
        polling,
        "github_api",
        lambda *args, **kwargs: pytest.fail("must not call GitHub during backoff"),
    )

    assert polling.poll_repository(REPOSITORY)["status"] == "backing_off"
    db.update_poll_state(REPOSITORY, backoff_until=None)
    monkeypatch.setattr(
        polling,
        "github_api",
        lambda *args, **kwargs: (
            403,
            {
                "x-ratelimit-remaining": "0",
                "x-ratelimit-reset": str(int(reset.timestamp())),
            },
            "{}",
        ),
    )

    assert polling.poll_repository(REPOSITORY)["status"] == "rate_limited"
    state = db.get_poll_state(REPOSITORY)
    assert datetime.fromisoformat(state["backoff_until"]) == reset.replace(microsecond=0)


def test_poll_secondary_rate_limit_honors_retry_after(database, monkeypatch) -> None:
    monkeypatch.setattr(
        polling,
        "github_api",
        lambda *args, **kwargs: (
            403,
            {"x-ratelimit-remaining": "4200", "retry-after": "120"},
            "{}",
        ),
    )

    assert polling.poll_repository(REPOSITORY)["status"] == "rate_limited"
    until = datetime.fromisoformat(db.get_poll_state(REPOSITORY)["backoff_until"])
    assert 110 <= (until - datetime.now(timezone.utc)).total_seconds() <= 120


def test_poll_backs_off_on_server_error(database, monkeypatch) -> None:
    monkeypatch.setattr(
        polling,
        "github_api",
        lambda *args, **kwargs: (503, {"x-ratelimit-remaining": "10"}, "{}"),
    )

    with pytest.raises(RuntimeError, match="HTTP 503"):
        polling.poll_repository(REPOSITORY)

    assert db.get_poll_state(REPOSITORY)["backoff_until"] is not None


def test_closed_and_reopened_pr_does_not_duplicate_same_head(database, monkeypatch) -> None:
    responses = iter(
        [
            _response([_pull_request("a" * 40)]),
            _response([], etag='"closed"'),
            _response([_pull_request("a" * 40)], etag='"reopened"'),
        ]
    )
    monkeypatch.setattr(polling, "github_api", lambda *args, **kwargs: next(responses))

    polling.poll_repository(REPOSITORY)
    assert db.get_pr_head(REPOSITORY, 1) == "a" * 40
    polling.poll_repository(REPOSITORY)
    assert db.get_pr_head(REPOSITORY, 1) is None
    polling.poll_repository(REPOSITORY)

    assert len(db.list_jobs()) == 1


def test_poll_rejects_invalid_repository(database) -> None:
    with pytest.raises(ValueError, match="owner/repo"):
        polling.poll_repository("randcoo/ai-factory?state=all")

from pathlib import Path
import subprocess
from threading import Event

import pytest

from app.modules.agent_runner import review_repository
from app.modules.agent_runner.review_queue import ReviewQueueError


class FakeQueue:
    def get_job(self, job_id):
        return {
            "repository_id": "repo-id",
            "workspace_id": "workspace-id",
            "request_snapshot": {"repository": "owner/repository"},
            "pr_number": 7,
            "head_sha": "a" * 40,
        }


def test_repository_preparation_uses_isolated_git_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SSH_AUTH_SOCK", "/ambient/agent")
    monkeypatch.setenv("HTTPS_PROXY", "http://ambient-proxy.invalid")
    monkeypatch.setattr(review_repository, "_repository_access", lambda engine, job: ("ghes.example.invalid", "secret-token"))
    calls = []

    def run(argv, *, env, cwd=None, stop_event=None):
        calls.append((argv, env, cwd))
        return "a" * 40 if argv[0] == "git" and argv[1] == "rev-parse" else ""

    monkeypatch.setattr(review_repository, "_run", run)
    destination = tmp_path / "repo"

    review_repository.prepare_task_repository(object(), FakeQueue(), {"job_id": "job-id"}, destination)

    assert calls[1][0][-1] == "+refs/pull/7/head:refs/remotes/origin/pr/7"
    for argv, env, _ in calls:
        assert "SSH_AUTH_SOCK" not in env
        assert "HTTPS_PROXY" not in env
        assert "HTTP_PROXY" not in env
        assert "NO_PROXY" not in env
        assert env["GIT_TERMINAL_PROMPT"] == "0"
        assert env["GIT_CONFIG_GLOBAL"] == "/dev/null"
        assert env["GIT_CONFIG_KEY_1"] == "http.followRedirects"
        assert env["GIT_CONFIG_VALUE_1"] == "false"
        assert "secret-token" not in " ".join(argv)


def test_repository_preparation_rejects_head_mismatch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(review_repository, "_repository_access", lambda engine, job: ("github.com", "token"))
    monkeypatch.setattr(review_repository, "_run", lambda *args, **kwargs: "b" * 40)

    with pytest.raises(ReviewQueueError) as error:
        review_repository.prepare_task_repository(object(), FakeQueue(), {"job_id": "job-id"}, tmp_path / "repo")

    assert error.value.code == "execution.repository_head_mismatch"


def test_git_cancellation_terminates_process_group(monkeypatch: pytest.MonkeyPatch) -> None:
    killed = []

    class FakeProcess:
        pid = 124

        def communicate(self, timeout=None):
            return "", ""

    monkeypatch.setattr(review_repository.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())
    monkeypatch.setattr(review_repository.os, "killpg", lambda pid, signal: killed.append((pid, signal)))
    stop = Event()
    stop.set()
    with pytest.raises(ReviewQueueError) as error:
        review_repository._run(["git", "clone"], env={}, stop_event=stop)
    assert error.value.code == "execution.repository_prepare_failed"
    assert killed == [(124, review_repository.signal.SIGTERM)]


def test_git_timeout_kills_process_group(monkeypatch: pytest.MonkeyPatch) -> None:
    killed = []

    class FakeProcess:
        pid = 123

        def __init__(self, *args, **kwargs):
            assert kwargs["start_new_session"] is True

        def communicate(self, input=None, timeout=None):
            if timeout is None:
                return "", ""
            raise subprocess.TimeoutExpired("git", timeout)

    monkeypatch.setattr(review_repository.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(review_repository.os, "killpg", lambda pid, signal: killed.append((pid, signal)))

    with pytest.raises(ReviewQueueError) as error:
        review_repository._run(["git", "clone"], env={})

    assert error.value.code == "execution.repository_prepare_failed"
    assert killed == [(123, review_repository.signal.SIGKILL)]

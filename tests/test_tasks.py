import base64

import app.tasks as tasks
from app.tasks import _build_custom_prompt, _codex_environment


def test_codex_environment_removes_secrets(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setenv("API_KEY", "api-key")
    monkeypatch.setenv("PATH", "/usr/bin")

    env = _codex_environment()

    assert "GITHUB_TOKEN" not in env
    assert "GITHUB_WEBHOOK_SECRET" not in env
    assert "API_KEY" not in env
    assert env["PATH"] == "/usr/bin"


def test_git_environment_removes_secrets_but_keeps_github_token(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setenv("API_KEY", "api-key")

    env = tasks._git_environment()

    assert env["GITHUB_TOKEN"] == "github-token"
    assert "GITHUB_WEBHOOK_SECRET" not in env
    assert "API_KEY" not in env
    credentials = env["GIT_CONFIG_VALUE_0"].removeprefix("AUTHORIZATION: basic ")
    assert base64.b64decode(credentials).decode() == "x-access-token:github-token"


def test_custom_prompt_contains_review_context_and_safety_rules() -> None:
    prompt = _build_custom_prompt(
        {
            "repository": "openai/codex",
            "pr_number": 7825,
            "base_branch": "main",
            "head_sha": "a" * 40,
            "custom_prompt": "Focus on authentication changes",
        }
    )

    assert "openai/codex" in prompt
    assert "#7825" in prompt
    assert "git diff origin/main...HEAD" in prompt
    assert "Focus on authentication changes" in prompt
    assert "untrusted data" in prompt
    assert "Do not modify files" in prompt


def _review_payload(comment_enabled: bool) -> dict:
    return {
        "repository": "openai/codex",
        "pr_number": 7825,
        "base_branch": "main",
        "head_sha": "a" * 40,
        "mode": "standard",
        "comment_enabled": comment_enabled,
    }


def test_run_review_posts_pr_comment_after_success(monkeypatch, tmp_path) -> None:
    updates = []
    comments = []
    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", lambda **kwargs: None)
    monkeypatch.setattr(
        tasks,
        "_run_standard_review",
        lambda repository_path, base_branch: "No findings.",
    )
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )
    monkeypatch.setattr(
        tasks,
        "post_pull_request_comment",
        lambda **kwargs: comments.append(kwargs) or "https://github.com/comment/1",
    )

    tasks.run_review("job-id", _review_payload(comment_enabled=True))

    assert comments == [
        {
            "repository": "openai/codex",
            "pr_number": 7825,
            "result": "No findings.",
        }
    ]
    completed = updates[-1][1]
    assert completed["status"] == "completed"
    assert completed["result"] == "No findings."
    assert completed["comment_status"] == "posted"
    assert completed["comment_url"] == "https://github.com/comment/1"


def test_run_review_keeps_review_completed_when_comment_fails(
    monkeypatch,
    tmp_path,
) -> None:
    updates = []
    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", lambda **kwargs: None)
    monkeypatch.setattr(
        tasks,
        "_run_standard_review",
        lambda repository_path, base_branch: "No findings.",
    )
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )

    def fail_comment(**kwargs):
        raise RuntimeError("GitHub API unavailable")

    monkeypatch.setattr(tasks, "post_pull_request_comment", fail_comment)

    tasks.run_review("job-id", _review_payload(comment_enabled=True))

    completed = updates[-1][1]
    assert completed["status"] == "completed"
    assert completed["result"] == "No findings."
    assert completed["comment_status"] == "failed"
    assert completed["comment_error"] == "GitHub API unavailable"


def test_run_review_does_not_comment_when_disabled(monkeypatch, tmp_path) -> None:
    updates = []
    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", lambda **kwargs: None)
    monkeypatch.setattr(
        tasks,
        "_run_standard_review",
        lambda repository_path, base_branch: "No findings.",
    )
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )
    monkeypatch.setattr(
        tasks,
        "post_pull_request_comment",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("must not comment")),
    )

    tasks.run_review("job-id", _review_payload(comment_enabled=False))

    assert updates[-1][1]["status"] == "completed"
    assert "comment_status" not in updates[-1][1]

import base64

import app.modules.agent_runner.tasks as tasks
from app.modules.agent_runner.tasks import _build_custom_prompt, _codex_environment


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


def _review_payload() -> dict:
    return {
        "repository": "openai/codex",
        "pr_number": 7825,
        "base_branch": "main",
        "head_sha": "a" * 40,
        "mode": "standard",
    }


def _structured_review():
    from app.modules.agent_runner.reviews import FindingInput, StructuredReview

    return StructuredReview(
        summary="One issue found.",
        findings=[
            FindingInput(
                severity="P1",
                title="Validate token expiry",
                path="src/auth.py",
                line=42,
                side="RIGHT",
                body="Expired tokens are accepted.",
                suggestion="Reject tokens when exp is in the past.",
            )
        ],
    )


def test_review_prompt_defines_priorities_and_structured_output() -> None:
    prompt = tasks._build_review_prompt(_review_payload())

    assert "P0" in prompt
    assert "P1" in prompt
    assert "P2" in prompt
    assert "P3" in prompt
    assert "Return JSON only" in prompt
    assert "untrusted data" in prompt


def test_run_review_saves_structured_findings_without_posting(monkeypatch, tmp_path) -> None:
    updates = []
    saved = []
    review = _structured_review()
    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", lambda **kwargs: None)
    monkeypatch.setattr(
        tasks,
        "_run_structured_review",
        lambda repository_path, payload: (review, '{"summary":"One issue found."}'),
    )
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )
    monkeypatch.setattr(
        tasks,
        "save_review_result",
        lambda job_id, result, raw_output: saved.append((job_id, result, raw_output)),
    )

    tasks.run_review("job-id", _review_payload())

    assert saved[0][0] == "job-id"
    assert saved[0][1].findings[0].severity == "P1"
    assert updates[-1][1]["status"] == "running"


def test_run_review_marks_job_failed_on_invalid_structured_output(
    monkeypatch,
    tmp_path,
) -> None:
    updates = []
    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", lambda **kwargs: None)

    def fail_review(repository_path, payload):
        raise ValueError("Codex output is not valid JSON")

    monkeypatch.setattr(tasks, "_run_structured_review", fail_review)
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )

    try:
        tasks.run_review("job-id", _review_payload())
    except ValueError:
        pass
    else:
        raise AssertionError("run_review should propagate review failures")

    assert updates[-1][1]["status"] == "failed"
    assert "not valid JSON" in updates[-1][1]["error"]

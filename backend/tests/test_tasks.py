import base64
import json
from pathlib import Path

import pytest

import app.modules.agent_runner.tasks as tasks
from app.modules.agent_runner.tasks import (
    _build_custom_prompt,
    _extract_qoder_result,
    _qoder_environment,
)


def test_qoder_environment_removes_github_secrets_and_keeps_auth(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    monkeypatch.setenv("GH_TOKEN", "secret-token")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setenv("API_KEY", "api-key")
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "qoder-token")
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(tasks, "QODER_CONFIG_DIR", "/data/qoder")

    env = _qoder_environment(Path("/tmp/repository"))

    assert "GITHUB_TOKEN" not in env
    assert "GH_TOKEN" not in env
    assert "GITHUB_WEBHOOK_SECRET" not in env
    assert "API_KEY" not in env
    assert env["QODER_PERSONAL_ACCESS_TOKEN"] == "qoder-token"
    assert env["QODER_CONFIG_DIR"] == "/data/qoder"
    assert env["NEXA_REVIEW_ROOT"] == "/tmp/repository"
    assert env["CI"] == "1"
    assert env["PATH"] == "/usr/bin"


def test_git_environment_removes_secrets_but_keeps_github_token(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")
    monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "webhook-secret")
    monkeypatch.setenv("API_KEY", "api-key")
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "qoder-token")

    env = tasks._git_environment()

    assert env["GITHUB_TOKEN"] == "github-token"
    assert "GITHUB_WEBHOOK_SECRET" not in env
    assert "API_KEY" not in env
    assert "QODER_PERSONAL_ACCESS_TOKEN" not in env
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
    assert "complete PR diff" in prompt
    assert "Focus on authentication changes" in prompt
    assert "untrusted data" in prompt
    assert "Do not run shell commands or modify files" in prompt


def test_extract_qoder_result_reads_transport_envelope() -> None:
    output = json.dumps(
        {
            "result": '{"summary":"ok","findings":[]}',
            "is_error": False,
            "metadata": "ignored",
        }
    )

    assert _extract_qoder_result(output) == '{"summary":"ok","findings":[]}'


def test_extract_qoder_result_rejects_missing_text() -> None:
    try:
        _extract_qoder_result('{"result":null}')
    except RuntimeError as exc:
        assert "missing a textual result" in str(exc)
    else:
        raise AssertionError("missing Qoder result should fail")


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
    assert "Simplified" in prompt
    assert "Chinese (zh)" in prompt
    assert "Korean (ko)" in prompt


def test_run_structured_review_builds_restricted_qoder_command(monkeypatch) -> None:
    captured = {"calls": []}
    monkeypatch.setattr(tasks, "QODER_COMMAND", "qoder")
    monkeypatch.setattr(tasks, "QODER_CONFIG_DIR", "/data/qoder")
    monkeypatch.setattr(tasks, "QODER_MAX_TURNS", 7)
    monkeypatch.setattr(tasks, "QODER_MODEL", "")
    monkeypatch.setenv("GITHUB_TOKEN", "github-secret")
    monkeypatch.setenv("API_KEY", "api-secret")
    monkeypatch.setenv("QODER_PERSONAL_ACCESS_TOKEN", "qoder-secret")

    def fake_run_command(args, *, input_text=None, env=None, cwd=None):
        captured["calls"].append(
            {
                "args": args,
                "input_text": input_text,
                "env": env,
                "cwd": cwd,
            }
        )
        if args[0] == "git":
            return "diff --git a/calculator.py b/calculator.py\n+return 1 / 0\n", ""
        return json.dumps({"result": '{"summary":"ok","findings":[]}'}), ""

    monkeypatch.setattr(tasks, "_run_command", fake_run_command)

    review, raw_output = tasks._run_structured_review(
        Path("/tmp/repository"),
        _review_payload(),
    )

    git_call, qoder_call = captured["calls"]
    assert git_call["args"] == [
        "git",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--find-renames",
        "origin/main...HEAD",
    ]
    assert git_call["cwd"] == Path("/tmp/repository")
    assert "GITHUB_TOKEN" not in git_call["env"]
    assert "API_KEY" not in git_call["env"]
    assert "QODER_PERSONAL_ACCESS_TOKEN" not in git_call["env"]
    assert git_call["env"]["GIT_CONFIG_GLOBAL"] == tasks.os.devnull

    args = qoder_call["args"]
    assert args[:2] == ["qoder", "--print"]
    assert args[args.index("--config-dir") + 1] == "/data/qoder"
    assert args[args.index("--cwd") + 1] == "/tmp/repository"
    assert args[args.index("--max-turns") + 1] == "7"
    assert "--strict-mcp-config" in args
    assert "--no-session-persistence" in args
    assert args[args.index("--tools") + 1] == "Read,Grep,Glob"
    assert args[args.index("--allowed-tools") + 1] == "Read,Grep,Glob"
    assert "Bash" not in args[args.index("--tools") + 1]
    settings = json.loads(args[args.index("--settings") + 1])
    hook = settings["hooks"]["PreToolUse"][0]
    assert hook["matcher"] == "Read|Grep|Glob"
    assert "qoder_path_guard.py" in hook["hooks"][0]["command"]
    assert qoder_call["env"]["NEXA_REVIEW_ROOT"] == "/tmp/repository"
    assert "diff --git a/calculator.py" in qoder_call["input_text"]
    assert "Output schema:" in qoder_call["input_text"]
    assert review.summary == "ok"
    assert raw_output == '{"summary":"ok","findings":[]}'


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
        raise ValueError("Qoder output is not valid JSON")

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


def test_review_rejects_symlink_escape_before_invoking_qoder(
    monkeypatch,
    tmp_path,
) -> None:
    secret = tmp_path / "outside-secret.txt"
    secret.write_text("secret", encoding="utf-8")
    updates = []

    def fake_clone(**kwargs):
        destination = kwargs["destination"]
        destination.mkdir()
        (destination / "leak.txt").symlink_to(secret)

    monkeypatch.setattr(tasks, "WORK_ROOT", tmp_path)
    monkeypatch.setattr(tasks, "_clone_repository", fake_clone)
    monkeypatch.setattr(
        tasks,
        "_run_structured_review",
        lambda *args: pytest.fail("Qoder must not run for an escaping symlink"),
    )
    monkeypatch.setattr(
        tasks,
        "update_job",
        lambda job_id, **fields: updates.append((job_id, fields)),
    )

    with pytest.raises(RuntimeError, match="symlink outside the review root"):
        tasks.run_review("job-id", _review_payload())

    assert updates[-1][1]["status"] == "failed"

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.modules.agent_runner import qoder_path_guard as guard


def _payload(tool_name: str, tool_input: dict, cwd: Path) -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "cwd": str(cwd),
    }


def test_guard_allows_reads_and_searches_inside_repository(tmp_path: Path) -> None:
    source = tmp_path / "src" / "calculator.py"
    source.parent.mkdir()
    source.write_text("return 1 / 0\n", encoding="utf-8")

    assert guard.evaluate(_payload("Read", {"file_path": "src/calculator.py"}, tmp_path), str(tmp_path)) is None
    assert guard.evaluate(_payload("Read", {"file_path": str(source)}, tmp_path), str(tmp_path)) is None
    assert guard.evaluate(_payload("Grep", {"pattern": "divide"}, tmp_path), str(tmp_path)) is None
    assert guard.evaluate(_payload("Grep", {"pattern": "divide", "glob": "**/*.py"}, tmp_path), str(tmp_path)) is None
    assert guard.evaluate(_payload("Glob", {"pattern": "src/**/*.py"}, tmp_path), str(tmp_path)) is None


@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Read", {"file_path": "/etc/passwd"}),
        ("Read", {"file_path": "../outside.txt"}),
        ("Read", {"file_path": "~/secret.txt"}),
        ("Grep", {"pattern": "secret", "path": "/proc/self/environ"}),
        ("Glob", {"pattern": "/etc/*"}),
        ("Glob", {"pattern": "*.py", "path": "../outside"}),
        ("Glob", {"pattern": "*/../../../etc/passwd"}),
        ("Glob", {"pattern": "@(../outside|*.py)"}),
    ],
)
def test_guard_denies_paths_outside_repository(
    tmp_path: Path,
    tool_name: str,
    tool_input: dict,
) -> None:
    reason = guard.evaluate(_payload(tool_name, tool_input, tmp_path), str(tmp_path))

    assert reason is not None
    assert "Nexa review path policy" in reason


def test_guard_denies_symlink_escape(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (repository / "leak.txt").symlink_to(outside)

    for tool_name, tool_input in (
        ("Read", {"file_path": "leak.txt"}),
        ("Grep", {"pattern": "secret", "path": "leak.txt"}),
        ("Glob", {"pattern": "leak.txt"}),
    ):
        reason = guard.evaluate(_payload(tool_name, tool_input, repository), str(repository))
        assert reason is not None
        assert "escapes the review repository" in reason


def test_guard_fails_closed_for_unexpected_input(tmp_path: Path) -> None:
    assert guard.evaluate(_payload("Bash", {"command": "id"}, tmp_path), str(tmp_path)) is not None
    assert guard.evaluate(_payload("Read", {"file_path": "file.py"}, tmp_path), None) is not None
    assert guard.evaluate([], str(tmp_path)) is not None


def test_hook_process_returns_blocking_exit_code(tmp_path: Path) -> None:
    guard_path = Path(guard.__file__).resolve()
    env = {**os.environ, "NEXA_REVIEW_ROOT": str(tmp_path)}
    allowed = subprocess.run(
        [sys.executable, str(guard_path)],
        input=json.dumps(_payload("Read", {"file_path": "calculator.py"}, tmp_path)),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    blocked = subprocess.run(
        [sys.executable, str(guard_path)],
        input=json.dumps(_payload("Read", {"file_path": "/etc/passwd"}, tmp_path)),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    malformed = subprocess.run(
        [sys.executable, str(guard_path)],
        input="not-json",
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )

    assert allowed.returncode == 0
    assert blocked.returncode == 2
    assert "escapes the review repository" in blocked.stderr
    assert malformed.returncode == 2

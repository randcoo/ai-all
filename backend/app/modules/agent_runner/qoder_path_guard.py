import json
import os
import sys
from pathlib import Path


def _denied(reason: str) -> str:
    return f"Nexa review path policy: {reason}"


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _resolve(path: Path) -> Path:
    return path.resolve(strict=False)


def _validate_path(value: object, root: Path, cwd: Path) -> str | None:
    if not isinstance(value, str) or not value or "\x00" in value:
        return _denied("tool path must be a non-empty string")
    if value.startswith("~"):
        return _denied("home-relative paths are not allowed")
    path = Path(value)
    candidate = path if path.is_absolute() else cwd / path
    try:
        resolved = _resolve(candidate)
    except (OSError, RuntimeError) as exc:
        return _denied(f"tool path cannot be resolved: {exc}")
    if not _is_within(resolved, root):
        return _denied("tool path escapes the review repository")
    return None


def _validate_glob(value: object, root: Path, cwd: Path) -> str | None:
    if not isinstance(value, str) or not value or "\x00" in value:
        return _denied("glob pattern must be a non-empty string")
    if value.startswith("~"):
        return _denied("home-relative paths are not allowed")
    if ".." in value:
        return _denied("parent traversal is not allowed in glob patterns")

    path = Path(value)
    candidate = path if path.is_absolute() else cwd / path
    parts = candidate.parts
    prefix = Path(parts[0])
    for part in parts[1:]:
        if any(character in part for character in "*?[{"):
            break
        prefix /= part
    try:
        resolved_prefix = _resolve(prefix)
    except (OSError, RuntimeError) as exc:
        return _denied(f"glob path cannot be resolved: {exc}")
    if not _is_within(resolved_prefix, root):
        return _denied("glob pattern escapes the review repository")
    return None


def evaluate(payload: object, review_root: str | None) -> str | None:
    if not isinstance(payload, dict):
        return _denied("hook input must be a JSON object")
    if payload.get("hook_event_name") != "PreToolUse":
        return _denied("unexpected hook event")
    if not review_root:
        return _denied("review root is not configured")
    try:
        root = _resolve(Path(review_root))
    except (OSError, RuntimeError) as exc:
        return _denied(f"review root cannot be resolved: {exc}")
    if not root.is_dir():
        return _denied("review root is not a directory")

    cwd_value = payload.get("cwd")
    if not isinstance(cwd_value, str) or not cwd_value:
        return _denied("hook working directory is missing")
    cwd_path = Path(cwd_value)
    cwd = cwd_path if cwd_path.is_absolute() else root / cwd_path
    try:
        cwd = _resolve(cwd)
    except (OSError, RuntimeError) as exc:
        return _denied(f"working directory cannot be resolved: {exc}")
    if not _is_within(cwd, root):
        return _denied("working directory escapes the review repository")

    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return _denied("tool identity or input is missing")

    if tool_name == "Read":
        reason = _validate_path(tool_input.get("file_path"), root, cwd)
        if reason:
            return reason
        if "path" in tool_input:
            return _validate_path(tool_input["path"], root, cwd)
        return None

    if tool_name in {"Grep", "Glob"}:
        if "path" in tool_input:
            reason = _validate_path(tool_input["path"], root, cwd)
            if reason:
                return reason
        if tool_name == "Glob":
            return _validate_glob(tool_input.get("pattern"), root, cwd)
        if "glob" in tool_input:
            return _validate_glob(tool_input["glob"], root, cwd)
        return None

    return _denied(f"tool {tool_name!r} is not permitted during review")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        print(_denied("hook input is not valid JSON"), file=sys.stderr)
        return 2
    reason = evaluate(payload, os.environ.get("NEXA_REVIEW_ROOT"))
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

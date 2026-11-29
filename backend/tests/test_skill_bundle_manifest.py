from pathlib import Path

import pytest

from app.modules.agent_runner.skill_bundles import (
    SkillBundleError,
    canonical_checksum,
    validate_manifest,
    verify_local_source,
)


def manifest(**overrides):
    value = {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review", "version": 1,
        "status": "draft",
        "skills": [{"name": "correctness-review", "entry": "SKILL.md", "invocation": "automatic"}],
        "tools": {"mode": "allowlist", "allow": ["Read", "Grep", "Glob"]},
        "mcp_servers": {"mode": "allowlist", "allow": []},
        "provider_adaptations": {
            "qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"},
            "codex": {"permission_profile": "nexa-review", "sandbox": "read-only", "approval_policy": "never", "structured_output": "output_schema", "session_mode": "ephemeral"},
        },
        "compatibility": {
            "providers": ["qoder", "codex"],
            "required_capabilities": ["structured_output", "repository_read"],
            "forbidden_capabilities": ["write", "command_network"],
        },
    }
    value.update(overrides)
    return value


def test_manifest_policy_and_closed_adaptations() -> None:
    assert validate_manifest(manifest())["kind"] == "SkillBundle"
    with pytest.raises(SkillBundleError):
        validate_manifest(manifest(tools={"mode": "allowlist", "allow": ["Bash"]}))
    with pytest.raises(SkillBundleError):
        validate_manifest(manifest(mcp_servers={"mode": "allowlist", "allow": [{"id": "repo-mcp", "trust": "repository", "enabled": True}]}))
    with pytest.raises(SkillBundleError):
        validate_manifest(manifest(provider_adaptations={"qoder": {"tools_flag": "--tools"}}))
    with pytest.raises(SkillBundleError):
        validate_manifest(manifest(command="rm -rf /"))


def test_checksum_is_canonical_and_status_independent() -> None:
    first = manifest()
    second = dict(reversed(list(first.items())))
    assert canonical_checksum(first) == canonical_checksum(second)
    assert canonical_checksum(first) == canonical_checksum(manifest(status="published"))
    assert canonical_checksum(first) != canonical_checksum(manifest(version=2))


def test_local_source_confinement_entries_and_checksum(tmp_path: Path) -> None:
    root = tmp_path / "bundles"
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\nRead only.\n")
    (source / "notes.txt").write_text("notes\n")
    result = verify_local_source(root, source, manifest())
    assert result["source_checksum"].startswith("sha256:")
    assert result["source_checksum"] == verify_local_source(root, source, manifest())["source_checksum"]

    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(SkillBundleError) as escaped:
        verify_local_source(root, outside, manifest())
    assert escaped.value.code == "skill_bundle.source_outside_root"

    (source / "SKILL.md").unlink()
    with pytest.raises(SkillBundleError) as missing:
        verify_local_source(root, source, manifest())
    assert missing.value.code == "skill_bundle.entry_missing"


def test_git_metadata_is_excluded_from_source_checksum(tmp_path: Path) -> None:
    root = tmp_path / "bundles"
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\n")
    git_dir = source / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("first clone\n")

    first = verify_local_source(root, source, manifest(), exclude_git_metadata=True)
    (git_dir / "config").write_text("second clone\n")
    second = verify_local_source(root, source, manifest(), exclude_git_metadata=True)

    assert first["source_checksum"] == second["source_checksum"]


def test_symlink_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "bundles"
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\n")
    (source / "escape").symlink_to(tmp_path)
    with pytest.raises(SkillBundleError) as caught:
        verify_local_source(root, source, manifest())
    assert caught.value.code == "skill_bundle.symlink_forbidden"

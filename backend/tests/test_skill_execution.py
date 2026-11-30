import hashlib
import os
from pathlib import Path
import stat

import pytest

from app.modules.agent_runner.provider_execution import ProviderExecutionError
from app.modules.agent_runner.skill_bundles import SkillBundleError, canonical_checksum, verify_local_source
from app.modules.agent_runner.skill_execution import capture_skill_snapshot, materialize_skill_snapshot


def _snapshot(invocation="automatic"):
    content = "# Review\nRead only.\n"
    manifest = {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review", "version": 1,
        "status": "published",
        "skills": [{"name": "correctness-review", "entry": "SKILL.md", "invocation": invocation}],
        "tools": {"mode": "allowlist", "allow": ["Read", "Grep", "Glob"]},
        "mcp_servers": {"mode": "allowlist", "allow": []},
        "provider_adaptations": {
            "qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"},
            "codex": {"permission_profile": "nexa-review", "sandbox": "read-only", "approval_policy": "never", "structured_output": "output_schema", "session_mode": "ephemeral"},
        },
        "compatibility": {
            "providers": ["qoder", "codex"], "required_capabilities": ["structured_output", "repository_read"],
            "forbidden_capabilities": ["write", "command_network"],
        },
    }
    return {
        "skill_version_id": "version-id", "key": "read-only-review", "version": 1,
        "checksum": canonical_checksum(manifest), "source_ref": "sha256:" + "b" * 64,
        "manifest": manifest,
        "selected_provider_adaptation": {
            "tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence",
        },
        "skill_entries": [{
            "name": "correctness-review", "entry": "SKILL.md", "invocation": invocation,
            "content": content, "content_checksum": "sha256:" + hashlib.sha256(content.encode()).hexdigest(),
        }],
    }


def test_materializes_native_skill_with_deterministic_frontmatter(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o700)

    names = materialize_skill_snapshot(_snapshot(), home, "qoder")

    path = home / "skills" / "correctness-review" / "SKILL.md"
    assert names == ["correctness-review"]
    assert path.read_text() == (
        "---\nname: correctness-review\n"
        "description: Use the published correctness-review Nexa skill for this pull request review.\n"
        "---\n# Review\nRead only.\n"
    )
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert list(home.rglob("*")) == [home / "skills", path.parent, path]


def test_explicit_skill_disables_model_invocation(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    assert materialize_skill_snapshot(_snapshot("explicit"), home, "qoder") == []
    assert "disable-model-invocation: true" in (home / "skills/correctness-review/SKILL.md").read_text()


def test_codex_adaptation_materializes_same_native_layout(tmp_path: Path) -> None:
    snapshot = _snapshot()
    snapshot["selected_provider_adaptation"] = snapshot["manifest"]["provider_adaptations"]["codex"]
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    assert materialize_skill_snapshot(snapshot, home, "codex") == ["correctness-review"]
    assert (home / "skills/correctness-review/SKILL.md").is_file()


def test_codex_explicit_skill_uses_non_implicit_policy(tmp_path: Path) -> None:
    snapshot = _snapshot("explicit")
    snapshot["selected_provider_adaptation"] = snapshot["manifest"]["provider_adaptations"]["codex"]
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    assert materialize_skill_snapshot(snapshot, home, "codex") == []
    directory = home / "skills" / "correctness-review"
    assert (directory / "SKILL.md").is_file()
    assert (directory / "agents" / "openai.yaml").read_text() == "policy:\n  allow_implicit_invocation: false\n"


def test_incomplete_and_tampered_snapshots_fail_before_writing(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    incomplete = _snapshot()
    del incomplete["skill_entries"]
    with pytest.raises(ProviderExecutionError) as missing:
        materialize_skill_snapshot(incomplete, home, "qoder")
    assert missing.value.code == "execution.skill_snapshot_incomplete"

    tampered = _snapshot()
    tampered["skill_entries"][0]["content"] = "tampered\n"
    with pytest.raises(ProviderExecutionError) as changed:
        materialize_skill_snapshot(tampered, home, "qoder")
    assert changed.value.code == "execution.skill_snapshot_invalid"
    assert list(home.iterdir()) == []


@pytest.mark.parametrize("content", ["x" * (64 * 1024 + 1), "nul\0byte", "\ud800"])
def test_invalid_entry_content_is_rejected(tmp_path: Path, content: str) -> None:
    snapshot = _snapshot()
    snapshot["skill_entries"][0]["content"] = content
    snapshot["skill_entries"][0]["content_checksum"] = "sha256:" + "0" * 64
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    with pytest.raises(ProviderExecutionError) as caught:
        materialize_skill_snapshot(snapshot, home, "qoder")
    assert caught.value.code == "execution.skill_snapshot_invalid"
    assert list(home.iterdir()) == []


def test_malformed_entry_name_returns_typed_error(tmp_path: Path) -> None:
    snapshot = _snapshot()
    snapshot["skill_entries"][0]["name"] = []
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    with pytest.raises(ProviderExecutionError) as caught:
        materialize_skill_snapshot(snapshot, home, "qoder")
    assert caught.value.code == "execution.skill_snapshot_invalid"
    assert list(home.iterdir()) == []


def test_manifest_traversal_and_duplicate_names_are_rejected(tmp_path: Path) -> None:
    for mutate in ("traversal", "duplicate"):
        snapshot = _snapshot()
        if mutate == "traversal":
            snapshot["manifest"]["skills"][0]["entry"] = "../escape.md"
            snapshot["skill_entries"][0]["entry"] = "../escape.md"
        else:
            duplicate = dict(snapshot["manifest"]["skills"][0])
            snapshot["manifest"]["skills"].append(duplicate)
            snapshot["skill_entries"].append(dict(snapshot["skill_entries"][0]))
        snapshot["checksum"] = canonical_checksum(snapshot["manifest"])
        home = tmp_path / mutate
        home.mkdir(mode=0o700)
        with pytest.raises(ProviderExecutionError) as caught:
            materialize_skill_snapshot(snapshot, home, "qoder")
        assert caught.value.code == "execution.skill_snapshot_invalid"
        assert list(home.iterdir()) == []


def test_total_entry_size_limit_is_enforced(tmp_path: Path) -> None:
    snapshot = _snapshot()
    content = "x" * (64 * 1024)
    checksum = "sha256:" + hashlib.sha256(content.encode()).hexdigest()
    snapshot["manifest"]["skills"] = [
        {"name": f"skill-{index}", "entry": "SKILL.md", "invocation": "automatic"}
        for index in range(17)
    ]
    snapshot["skill_entries"] = [
        {"name": f"skill-{index}", "entry": "SKILL.md", "invocation": "automatic", "content": content, "content_checksum": checksum}
        for index in range(17)
    ]
    snapshot["checksum"] = canonical_checksum(snapshot["manifest"])
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    with pytest.raises(ProviderExecutionError) as caught:
        materialize_skill_snapshot(snapshot, home, "qoder")
    assert caught.value.code == "execution.skill_snapshot_invalid"
    assert list(home.iterdir()) == []


def test_verify_local_source_streams_file_bytes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    data = b"x" * (2 * 1024 * 1024)
    (source / "large.bin").write_bytes(data)
    snapshot = _snapshot()
    manifest = snapshot["manifest"]
    manifest["skills"][0]["entry"] = "large.bin"

    def forbidden(self):
        raise AssertionError("source verification must stream bytes")

    monkeypatch.setattr(Path, "read_bytes", forbidden)
    verified = verify_local_source(tmp_path, source, manifest)
    digest = hashlib.sha256(b"large.bin\0" + data + b"\0").hexdigest()
    assert verified["source_checksum"] == "sha256:" + digest


def _capture_row(root: Path, data: bytes):
    source = root / "source"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_bytes(data)
    snapshot = _snapshot()
    manifest = snapshot["manifest"]
    verified = verify_local_source(root, source, manifest)
    return {
        "id": "version-id", "version": 1, "checksum": canonical_checksum(manifest),
        "source_type": "local", "source_uri": str(source), "source_ref": verified["source_checksum"],
        "manifest": manifest,
    }


def test_capture_rejects_concurrent_entry_replacement(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    original = b"# Review\nRead only.\n"
    row = _capture_row(tmp_path, original)
    path = tmp_path / "source" / "SKILL.md"
    attacked = False
    real_fdopen = os.fdopen
    real_read = os.read

    def tampered_fdopen(fd, *args, **kwargs):
        stream = real_fdopen(fd, *args, **kwargs)

        class TamperedStream:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                stream.close()

            def read(self, size=-1):
                nonlocal attacked
                if not attacked:
                    attacked = True
                    path.write_bytes(b"tampered\n")
                    data = stream.read(size)
                    path.write_bytes(original)
                    return data
                return stream.read(size)

        return TamperedStream()

    def tampered_read(fd, size):
        nonlocal attacked
        if not attacked:
            attacked = True
            path.write_bytes(b"tampered\n")
            data = real_read(fd, size)
            path.write_bytes(original)
            return data
        return real_read(fd, size)

    monkeypatch.setattr(os, "fdopen", tampered_fdopen)
    monkeypatch.setattr(os, "read", tampered_read)
    with pytest.raises(SkillBundleError) as caught:
        capture_skill_snapshot(row, "qoder", tmp_path)
    assert caught.value.code == "skill_bundle.source_changed"


def test_capture_rejects_intermediate_directory_symlink(tmp_path: Path) -> None:
    row = _capture_row(tmp_path, b"# Review\nRead only.\n")
    outside = tmp_path / "outside"
    (tmp_path / "source").rename(outside)
    root = tmp_path / "root"
    root.mkdir()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    row["source_uri"] = str(root / "linked")
    with pytest.raises(SkillBundleError) as caught:
        capture_skill_snapshot(row, "qoder", root)
    assert caught.value.code in {"skill_bundle.source_changed", "skill_bundle.symlink_forbidden"}


@pytest.mark.parametrize("data,code", [
    (b"x" * (64 * 1024 + 1), "skill_bundle.entry_too_large"),
    (b"\xff", "skill_bundle.entry_not_text"),
    (b"nul\0byte", "skill_bundle.entry_not_text"),
])
def test_capture_rejects_oversized_or_non_text_entries(tmp_path: Path, data: bytes, code: str) -> None:
    row = _capture_row(tmp_path, data)
    with pytest.raises(SkillBundleError) as caught:
        capture_skill_snapshot(row, "qoder", tmp_path)
    assert caught.value.code == code

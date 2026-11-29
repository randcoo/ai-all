from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert

from app.db import schema as domain
from app.modules.agent_runner.skill_bundles import SkillBundleError, SkillBundleService


def _workspace(engine) -> str:
    workspace_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"skills-{workspace_id}", name="Skill Test",
        ))
    return workspace_id


def _manifest(version: int = 1, status: str = "draft") -> dict:
    return {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review",
        "version": version, "status": status,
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


def test_create_publish_snapshot_source_change_and_archive(migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    root = tmp_path / "bundles"
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\nRead only.\n")
    service = SkillBundleService(engine, root)

    bundle = service.create(workspace_id, "read-only-review", "Review", "Read-only review", str(source), _manifest())
    draft = service.list_versions(bundle["id"], workspace_id)[0]
    published = service.publish(draft["id"], workspace_id, draft["etag"])
    assert published["status"] == "published"
    snapshot = service.snapshot(published["id"], workspace_id, "codex")
    assert snapshot["selected_provider_adaptation"]["permission_profile"] == "nexa-review"
    assert "secret" not in snapshot and "command" not in snapshot

    current = service.get(bundle["id"], workspace_id)
    second = service.create_draft(bundle["id"], workspace_id, str(source), _manifest(2), current["etag"])
    (source / "SKILL.md").write_text("# Review\nChanged after verification.\n")
    with pytest.raises(SkillBundleError) as changed:
        service.publish(second["id"], workspace_id, second["etag"])
    assert changed.value.code == "skill_bundle.source_changed"

    current = service.get(bundle["id"], workspace_id)
    third = service.create_draft(bundle["id"], workspace_id, str(source), _manifest(3), current["etag"])
    third_published = service.publish(third["id"], workspace_id, third["etag"])
    assert third_published["status"] == "published"
    versions = service.list_versions(bundle["id"], workspace_id)
    assert next(item for item in versions if item["version"] == 1)["status"] == "archived"

    with pytest.raises(SkillBundleError) as immutable:
        service.update_draft(third_published["id"], workspace_id, _manifest(3, "published"), third_published["etag"])
    assert immutable.value.code == "skill_bundle.version_immutable"

    current = service.get(bundle["id"], workspace_id)
    service.delete(bundle["id"], workspace_id, current["etag"])
    assert service.list(workspace_id) == []
    engine.dispose()

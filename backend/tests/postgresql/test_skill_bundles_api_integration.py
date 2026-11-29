from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert

import app.main as main
import app.core.security as security
import app.modules.agent_runner.skill_bundle_router as skill_router
from app.db import schema as domain
from app.modules.agent_runner.skill_bundles import SkillBundleService


PREFIX = "/api/agent-runner/v1/workspaces/{workspace}/skill-bundles"


def _manifest(version: int = 1) -> dict:
    return {
        "kind": "SkillBundle", "schema_version": 1, "key": "read-only-review",
        "version": version, "status": "draft",
        "skills": [{"name": "review", "entry": "SKILL.md", "invocation": "automatic"}],
        "tools": {"mode": "allowlist", "allow": ["Read", "Grep", "Glob"]},
        "mcp_servers": {"mode": "allowlist", "allow": []},
        "provider_adaptations": {
            "qoder": {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"},
            "codex": {"permission_profile": "nexa-review", "sandbox": "read-only", "approval_policy": "never", "structured_output": "output_schema", "session_mode": "ephemeral"},
        },
        "compatibility": {"providers": ["qoder", "codex"], "required_capabilities": ["structured_output", "repository_read"], "forbidden_capabilities": ["write", "command_network"]},
    }


def test_skill_bundle_api_with_postgresql(monkeypatch, migrated_database, tmp_path: Path) -> None:
    engine = create_engine(migrated_database)
    workspace_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2da0"
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug="skill-bundle-api", name="Skill API",
        ))
    root = tmp_path / "bundles"
    source = root / "review"
    source.mkdir(parents=True)
    (source / "SKILL.md").write_text("# Review\nRead only.\n")
    service = SkillBundleService(engine, root)
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[skill_router.get_skill_bundle_service] = lambda: service
    headers = {"X-API-Key": "test-key"}
    url = PREFIX.format(workspace=workspace_id)
    try:
        with TestClient(main.app) as client:
            created = client.post(url, json={
                "key": "read-only-review", "name": "Review", "description": "Read-only review",
                "source_uri": str(source), "manifest": _manifest(),
            }, headers=headers)
            assert created.status_code == 200
            bundle_id = created.json()["id"]

            versions = client.get(f"{url}/{bundle_id}/versions", headers=headers).json()
            published = client.post(
                f"{url}/versions/{versions[0]['id']}/publish",
                headers={**headers, "If-Match": versions[0]["etag"]},
            )
            assert published.status_code == 200

            snapshot = client.post(
                f"{url}/versions/{versions[0]['id']}/snapshot",
                json={"provider": "codex"}, headers=headers,
            )
            assert snapshot.status_code == 200
            assert snapshot.json()["selected_provider_adaptation"]["permission_profile"] == "nexa-review"

            current = client.get(f"{url}/{bundle_id}", headers=headers)
            deleted = client.delete(f"{url}/{bundle_id}", headers={**headers, "If-Match": current.headers["etag"]})
            assert deleted.status_code == 204
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert

from app.db import schema as domain
from app.modules.agent_runner.prompt_templates import PromptTemplateError, PromptTemplateService


def _workspace(engine) -> str:
    workspace_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"prompts-{workspace_id}", name="Prompt Test",
        ))
    return workspace_id


def _manifest(content: str = "Review {{repository}} PR #{{pull_request_number}}.", version: int = 1, status: str = "draft") -> dict:
    return {
        "kind": "PromptTemplate", "schema_version": 1, "key": "review-default",
        "version": version, "status": status,
        "variables": {
            "repository": {"type": "string", "required": True},
            "pull_request_number": {"type": "integer", "required": True},
        },
        "content": content,
    }


def test_create_publish_snapshot_new_version_and_archive(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = PromptTemplateService(engine)

    template = service.create(workspace_id, "review-default", "Default", "Review", _manifest())
    versions = service.list_versions(template["id"], workspace_id)
    draft = versions[0]
    assert draft["status"] == "draft"

    published = service.publish(draft["id"], workspace_id, draft["etag"])
    assert published["status"] == "published"
    snapshot = service.snapshot(published["id"], workspace_id, {"repository": "owner/repo", "pull_request_number": 7})
    assert snapshot["checksum"] == published["checksum"]
    assert snapshot["rendered_content_hash"].startswith("sha256:")

    second_draft = service.create_draft(template["id"], workspace_id, _manifest("Review carefully {{repository}}.", 2), template["etag"])
    assert second_draft["version"] == 2
    updated = service.update_draft(second_draft["id"], workspace_id, _manifest("Review carefully {{repository}} #{{pull_request_number}}.", 2), second_draft["etag"])
    second_published = service.publish(updated["id"], workspace_id, updated["etag"])
    assert second_published["status"] == "published"
    old = service.list_versions(template["id"], workspace_id)
    assert next(item for item in old if item["version"] == 1)["status"] == "archived"

    with pytest.raises(PromptTemplateError) as immutable:
        service.update_draft(second_published["id"], workspace_id, _manifest("Changed", 2, "published"), second_published["etag"])
    assert immutable.value.code == "prompt_template.version_immutable"

    current_template = service.get(template["id"], workspace_id)
    service.delete(template["id"], workspace_id, current_template["etag"])
    assert service.list(workspace_id) == []
    with pytest.raises(PromptTemplateError):
        service.snapshot(published["id"], workspace_id, {"repository": "owner/repo", "pull_request_number": 7})
    assert service.snapshot(second_published["id"], workspace_id, {"repository": "owner/repo", "pull_request_number": 7})["version"] == 2
    engine.dispose()


def test_missing_snapshot_value_and_duplicate_key(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = PromptTemplateService(engine)
    template = service.create(workspace_id, "review-default", "Default", "Review", _manifest())
    with pytest.raises(PromptTemplateError) as duplicate:
        service.create(workspace_id, "review-default", "Other", "Review", _manifest())
    assert duplicate.value.status == 409
    draft = service.list_versions(template["id"], workspace_id)[0]
    published = service.publish(draft["id"], workspace_id, draft["etag"])
    with pytest.raises(PromptTemplateError) as missing:
        service.snapshot(published["id"], workspace_id, {"repository": "owner/repo"})
    assert missing.value.code == "prompt_template.missing_value"
    engine.dispose()

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, text

from app.db import schema as domain
from app.modules.agent_runner.model_profiles import ModelProfileError, ModelProfileService


def _workspace(engine) -> str:
    workspace_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"models-{workspace_id}", name="Model Test",
        ))
    return workspace_id


def test_create_default_update_delete_and_snapshot(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = ModelProfileService(engine)

    first = service.create(workspace_id, "qoder", "Fast", "qoder-fast", {"temperature": 0.1}, True)
    second = service.create(workspace_id, "qoder", "Deep", "qoder-deep", {"reasoning_effort": "high"})
    assert service.get(first["id"], workspace_id)["is_default"] is True

    switched = service.set_default(second["id"], workspace_id, second["etag"])
    assert switched["is_default"] is True
    assert service.get(first["id"], workspace_id)["is_default"] is False

    with pytest.raises(ModelProfileError) as missing:
        service.update(first["id"], workspace_id, None, name="Renamed")
    assert missing.value.status == 428
    with pytest.raises(ModelProfileError) as stale:
        service.update(first["id"], workspace_id, first["etag"], name="Renamed")
    assert stale.value.status == 409

    updated = service.update(first["id"], workspace_id, service.get(first["id"], workspace_id)["etag"], name="Renamed", parameters={"max_turns": 30})
    assert updated["name"] == "Renamed"
    snapshot = service.snapshot(first["id"], workspace_id)
    assert snapshot["model_profile_id"] == first["id"]
    assert not {"credential_id", "secret", "ciphertext", "token"} & snapshot.keys()

    service.delete(first["id"], workspace_id, updated["etag"])
    assert first["id"] not in {item["id"] for item in service.list(workspace_id)}
    assert service.snapshot(first["id"], workspace_id)["model_id"] == "qoder-fast"
    engine.dispose()


def test_duplicate_name_and_disabled_provider(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = ModelProfileService(engine)
    service.create(workspace_id, "qoder", "Duplicate", "model-1")
    with pytest.raises(ModelProfileError) as duplicate:
        service.create(workspace_id, "qoder", "Duplicate", "model-2")
    assert duplicate.value.status == 409

    with engine.begin() as connection:
        connection.execute(text("UPDATE integrations.provider_catalog SET enabled = false WHERE code = 'codex'"))
    with pytest.raises(ModelProfileError) as disabled:
        service.create(workspace_id, "codex", "Codex", "codex-1")
    assert disabled.value.code == "model_profile.provider_not_found"
    with engine.begin() as connection:
        connection.execute(text("UPDATE integrations.provider_catalog SET enabled = true WHERE code = 'codex'"))
    engine.dispose()


def test_cross_workspace_access_is_not_exposed(migrated_database) -> None:
    engine = create_engine(migrated_database)
    first_workspace = _workspace(engine)
    second_workspace = _workspace(engine)
    service = ModelProfileService(engine)
    profile = service.create(first_workspace, "qoder", "Private", "model-1")
    with pytest.raises(ModelProfileError) as caught:
        service.get(profile["id"], second_workspace)
    assert caught.value.status == 404
    engine.dispose()

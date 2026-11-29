from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, insert, text

from app.db import schema as domain
from app.modules.settings.errors import SettingsError
from app.modules.settings.service import SettingsService


LANGUAGE = "agent_runner.review.default_language"
FLAG = "agent_runner.review.enabled"


def _workspace(engine) -> str:
    workspace_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"settings-{workspace_id}", name="Settings Test",
        ))
    return workspace_id


def test_precedence_delete_fallback_and_snapshot(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = SettingsService(engine)

    default = service.resolve_setting(LANGUAGE, None, actor_role="member")
    assert default["effective_value"] == "en"
    assert default["source"] == "default"

    global_value = service.update_setting("global", None, LANGUAGE, "zh", default["etag"], "owner")
    workspace_value = service.update_setting("workspace", workspace_id, LANGUAGE, "ko", global_value["etag"], "admin")
    effective = service.resolve_setting(LANGUAGE, workspace_id, actor_role="member")
    assert effective["effective_value"] == "ko"
    assert effective["source"] == "workspace"

    service.delete_setting("workspace", workspace_id, LANGUAGE, workspace_value["etag"], "admin")
    assert service.resolve_setting(LANGUAGE, workspace_id, actor_role="member")["effective_value"] == "zh"
    service.delete_setting("global", None, LANGUAGE, global_value["etag"], "owner")
    assert service.resolve_setting(LANGUAGE, workspace_id, actor_role="member")["effective_value"] == "en"

    snapshot = service.snapshot(workspace_id, [LANGUAGE], [FLAG], "member")
    assert snapshot["settings"][0]["effective_value"] == "en"
    assert snapshot["feature_flags"][0]["effective_value"] is False
    engine.dispose()


def test_workspace_only_setting_resolves_default_and_override(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = SettingsService(engine)
    key = "agent_runner.poll.enabled"

    default = service.resolve_setting(key, workspace_id, actor_role="member")
    assert default["effective_value"] is False
    assert default["source"] == "default"

    updated = service.update_setting("workspace", workspace_id, key, True, default["etag"], "admin")
    assert updated["effective_value"] is True
    assert updated["source"] == "workspace"

    service.delete_setting("workspace", workspace_id, key, updated["etag"], "admin")
    fallback = service.resolve_setting(key, workspace_id, actor_role="member")
    assert fallback["effective_value"] is False
    assert fallback["source"] == "default"
    engine.dispose()


def test_etag_missing_stale_and_role_boundaries(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = SettingsService(engine)

    with pytest.raises(SettingsError) as missing:
        service.update_setting("global", None, LANGUAGE, "zh", None, "owner")
    assert missing.value.status == 428

    current = service.resolve_setting(LANGUAGE, None, actor_role="owner")
    with pytest.raises(SettingsError) as stale:
        service.update_setting("global", None, LANGUAGE, "zh", '"stale"', "owner")
    assert stale.value.status == 409
    assert service.resolve_setting(LANGUAGE, None, actor_role="member")["effective_value"] == "en"

    with pytest.raises(SettingsError) as forbidden:
        service.update_setting("global", None, LANGUAGE, "zh", current["etag"], "member")
    assert forbidden.value.status == 403

    workspace_current = service.resolve_setting(LANGUAGE, workspace_id, actor_role="admin")
    updated = service.update_setting("workspace", workspace_id, LANGUAGE, "ko", workspace_current["etag"], "admin")
    assert updated["effective_value"] == "ko"
    engine.dispose()


def test_incompatible_stored_schema_fails_closed(migrated_database) -> None:
    engine = create_engine(migrated_database)
    with engine.begin() as connection:
        connection.execute(insert(domain.settings).values(
            id=uuid4(), scope="global", key=LANGUAGE, value="en", schema_version=99,
        ))
    service = SettingsService(engine)
    with pytest.raises(SettingsError) as caught:
        service.resolve_setting(LANGUAGE, None, actor_role="member")
    assert caught.value.code == "setting.schema_incompatible"
    with engine.begin() as connection:
        connection.execute(delete(domain.settings).where(domain.settings.c.key == LANGUAGE, domain.settings.c.scope == "global"))
    engine.dispose()


def test_feature_flag_precedence_reason_and_etag(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = SettingsService(engine)

    default_flag = service.resolve_flag(FLAG, None, "member")
    assert default_flag["effective_value"] is False
    with pytest.raises(SettingsError) as reason:
        service.set_flag("global", None, FLAG, True, "", None, "owner")
    assert reason.value.code == "feature_flag.reason_required"

    global_flag = service.set_flag("global", None, FLAG, True, "setup complete", default_flag["etag"], "owner")
    assert global_flag["effective_value"] is True
    workspace_flag = service.set_flag("workspace", workspace_id, FLAG, False, "disabled here", global_flag["etag"], "admin")
    assert workspace_flag["effective_value"] is False
    assert service.resolve_flag(FLAG, workspace_id, "member")["source"] == "workspace"
    engine.dispose()


def test_audit_failure_rolls_back_setting_update(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = SettingsService(engine)
    current = service.resolve_setting(LANGUAGE, None, actor_role="owner")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE FUNCTION platform.reject_settings_audit() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'audit unavailable'; END; $$ LANGUAGE plpgsql"
        ))
        connection.execute(text(
            "CREATE TRIGGER reject_settings_audit BEFORE INSERT ON platform.audit_events "
            "FOR EACH ROW WHEN (NEW.action = 'settings.setting.update') "
            "EXECUTE FUNCTION platform.reject_settings_audit()"
        ))
    with pytest.raises(SettingsError) as caught:
        service.update_setting("global", None, LANGUAGE, "zh", current["etag"], "owner")
    assert caught.value.status == 503
    assert service.resolve_setting(LANGUAGE, None, actor_role="member")["effective_value"] == "en"
    with engine.begin() as connection:
        connection.execute(text("DROP TRIGGER reject_settings_audit ON platform.audit_events"))
        connection.execute(text("DROP FUNCTION platform.reject_settings_audit()"))
    engine.dispose()

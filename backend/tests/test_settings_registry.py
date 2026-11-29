from uuid import uuid4

import pytest

from app.modules.settings.definitions import REGISTRY, ValueType
from app.modules.settings.errors import SettingsError
from app.modules.settings.validation import validate_value


def _setting(key: str, scope: str):
    return REGISTRY.get_setting(key, scope)


def test_initial_registry_catalog_and_unique_scope_keys() -> None:
    keys = {(definition.key, definition.scope) for definition in REGISTRY.settings}
    assert ("agent_runner.review.default_language", "global") in keys
    assert ("agent_runner.review.default_language", "workspace") in keys
    assert ("agent_runner.worker.reviewer_replicas", "global") in keys
    assert len(keys) == len(REGISTRY.settings)
    assert REGISTRY.get_flag("agent_runner.review.enabled").default is False


@pytest.mark.parametrize(
    ("key", "scope", "value"),
    [
        ("platform.ui.menu.agent_runner.visible", "global", True),
        ("agent_runner.worker.lease_ttl_seconds", "global", 60),
        ("agent_runner.review.default_language", "global", "zh"),
    ],
)
def test_valid_typed_values(key: str, scope: str, value) -> None:
    assert validate_value(_setting(key, scope), value) == value


@pytest.mark.parametrize(
    ("key", "scope", "value", "code"),
    [
        ("platform.ui.menu.agent_runner.visible", "global", "true", "setting.schema_violation"),
        ("agent_runner.review.default_language", "global", "fr", "setting.schema_violation"),
        ("agent_runner.worker.lease_ttl_seconds", "global", -1, "setting.schema_violation"),
        ("agent_runner.worker.reviewer_replicas", "global", 3, "setting.read_only"),
    ],
)
def test_invalid_values_fail_without_coercion(key: str, scope: str, value, code: str) -> None:
    with pytest.raises(SettingsError) as caught:
        validate_value(_setting(key, scope), value)
    assert caught.value.code == code


def test_resource_reference_and_secret_rejection() -> None:
    definition = REGISTRY.get_setting("agent_runner.review.default_language", "global")
    with pytest.raises(SettingsError) as caught:
        validate_value(definition, {"token": "do-not-store"})
    assert caught.value.code == "setting.secret_forbidden"

    resource_definition = REGISTRY.get_setting("agent_runner.review.default_language", "global")
    assert resource_definition.value_type is ValueType.ENUM


def test_unknown_key_and_problem_shape() -> None:
    with pytest.raises(SettingsError) as caught:
        REGISTRY.get_setting("unknown.key", "global")
    assert caught.value.status == 404
    problem = caught.value.problem()
    assert problem["status"] == 404
    assert problem["code"] == "settings.not_found"
    assert {"type", "title", "detail"} <= problem.keys()


def test_duration_and_resource_reference_validators() -> None:
    from app.modules.settings.definitions import SettingDefinition

    duration = SettingDefinition(
        key="test.duration", namespace="platform", scope="global",
        value_type=ValueType.DURATION, default=0,
    )
    assert validate_value(duration, 15) == 15
    with pytest.raises(SettingsError):
        validate_value(duration, "15s")

    reference = SettingDefinition(
        key="test.reference", namespace="agent_runner", scope="workspace",
        value_type=ValueType.RESOURCE_REFERENCE, default=None,
    )
    value = {"resource_type": "model_profile", "id": str(uuid4())}
    assert validate_value(reference, value) == value
    with pytest.raises(SettingsError):
        validate_value(reference, {"resource_type": "model_profile", "id": "not-a-uuid"})

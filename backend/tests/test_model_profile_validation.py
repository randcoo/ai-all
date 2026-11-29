import pytest

from app.modules.agent_runner.model_profiles import ModelProfileError, profile_etag, validate_parameters


def test_closed_parameters_accept_supported_values() -> None:
    parameters = {
        "temperature": 0.2,
        "max_turns": 20,
        "reasoning_effort": "high",
        "tool_policy": "read_only",
    }
    assert validate_parameters(parameters) == parameters


@pytest.mark.parametrize(
    "parameters",
    [
        {"temperature": -0.1},
        {"temperature": 2.1},
        {"temperature": True},
        {"max_turns": 0},
        {"max_turns": "20"},
        {"reasoning_effort": "extreme"},
        {"tool_policy": "workspace-write"},
        {"command": "rm -rf /"},
        {"api_key": "secret"},
    ],
)
def test_invalid_or_unsafe_parameters_are_rejected(parameters) -> None:
    with pytest.raises(ModelProfileError) as caught:
        validate_parameters(parameters)
    assert caught.value.code == "model_profile.parameter_invalid"


def test_etag_is_stable_and_sensitive_to_changes() -> None:
    row = {
        "id": "profile-1", "workspace_id": "workspace-1", "provider_code": "qoder",
        "name": "Default", "model_id": "model-1", "parameters": {"temperature": 0.2},
        "is_default": True, "deleted_at": None, "updated_at": "2026-11-29T00:00:00+00:00",
    }
    assert profile_etag(row) == profile_etag(dict(row))
    assert profile_etag(row) != profile_etag({**row, "model_id": "model-2"})

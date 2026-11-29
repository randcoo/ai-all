from dataclasses import dataclass
from enum import Enum
from typing import Any


from app.modules.settings.errors import SettingsError


class ValueType(str, Enum):
    BOOLEAN = "boolean"
    INTEGER = "integer"
    STRING = "string"
    ENUM = "enum"
    OBJECT = "object"
    DURATION = "duration"
    RESOURCE_REFERENCE = "resource_reference"


class Sensitivity(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    SECRET_REFERENCE = "secret-reference"


@dataclass(frozen=True)
class SettingDefinition:
    key: str
    namespace: str
    scope: str
    value_type: ValueType
    default: Any
    description: str = ""
    sensitivity: Sensitivity = Sensitivity.PUBLIC
    restart_required: bool = False
    audit: bool = True
    read_only: bool = False
    schema_version: int = 1
    allowed_values: tuple[Any, ...] = ()
    inherits_global: bool = False
    minimum: int | None = None


@dataclass(frozen=True)
class FeatureFlagDefinition:
    code: str
    namespace: str
    default: bool
    description: str = ""
    schema_version: int = 1


class Registry:
    def __init__(self, settings: tuple[SettingDefinition, ...], flags: tuple[FeatureFlagDefinition, ...]):
        self.settings = settings
        self.flags = flags
        self._settings = {(definition.key, definition.scope): definition for definition in settings}
        self._flags = {definition.code: definition for definition in flags}
        if len(self._settings) != len(settings):
            raise ValueError("Duplicate Setting key/scope definition")
        if len(self._flags) != len(flags):
            raise ValueError("Duplicate Feature Flag definition")

    def get_setting(self, key: str, scope: str) -> SettingDefinition:
        try:
            return self._settings[(key, scope)]
        except KeyError as exc:
            raise SettingsError(404, "settings.not_found", f"Unknown Setting key/scope: {key}/{scope}") from exc

    def get_flag(self, code: str) -> FeatureFlagDefinition:
        try:
            return self._flags[code]
        except KeyError as exc:
            raise SettingsError(404, "feature_flag.not_found", f"Unknown Feature Flag: {code}") from exc


def _setting(
    key: str,
    scope: str,
    value_type: ValueType,
    default: Any,
    *,
    namespace: str = "agent_runner",
    description: str = "",
    allowed_values: tuple[Any, ...] = (),
    inherits_global: bool = False,
    read_only: bool = False,
    minimum: int | None = None,
    restart_required: bool = False,
    sensitivity: Sensitivity = Sensitivity.PUBLIC,
) -> SettingDefinition:
    return SettingDefinition(
        key=key,
        namespace=namespace,
        scope=scope,
        value_type=value_type,
        default=default,
        description=description,
        allowed_values=allowed_values,
        inherits_global=inherits_global,
        read_only=read_only,
        minimum=minimum,
        restart_required=restart_required,
        sensitivity=sensitivity,
    )


REGISTRY = Registry(
    settings=(
        _setting("platform.ui.menu.agent_runner.visible", "global", ValueType.BOOLEAN, False, namespace="platform"),
        _setting("platform.feature.agent_runner.enabled", "global", ValueType.BOOLEAN, False, namespace="platform"),
        _setting("integrations.gh_cli.enabled", "global", ValueType.BOOLEAN, True, namespace="integrations"),
        _setting("integrations.gh_cli.auto_update", "global", ValueType.BOOLEAN, False, namespace="integrations"),
        _setting("agent_runner.review.default_language", "global", ValueType.ENUM, "en", allowed_values=("en", "zh", "ko")),
        _setting("agent_runner.worker.reviewer_replicas", "global", ValueType.INTEGER, 2, read_only=True, minimum=1),
        _setting("agent_runner.worker.heartbeat_interval_seconds", "global", ValueType.DURATION, 15, minimum=1),
        _setting("agent_runner.worker.lease_ttl_seconds", "global", ValueType.DURATION, 60, minimum=1),
        _setting("agent_runner.task.auto_retry_max", "global", ValueType.INTEGER, 3, minimum=0),
        _setting("platform.audit.retention_days", "global", ValueType.INTEGER, 90, namespace="platform", minimum=1),
        _setting("agent_runner.review.default_language", "workspace", ValueType.ENUM, None, allowed_values=("en", "zh", "ko"), inherits_global=True),
        _setting("agent_runner.poll.enabled", "workspace", ValueType.BOOLEAN, False),
        _setting("agent_runner.poll.interval_seconds", "workspace", ValueType.DURATION, 300, minimum=30),
        _setting("agent_runner.task.auto_retry_max", "workspace", ValueType.INTEGER, None, inherits_global=True, minimum=0),
    ),
    flags=(
        FeatureFlagDefinition("agent_runner.review.enabled", "agent_runner", False, "Allow Review execution"),
        FeatureFlagDefinition("agent_runner.synthesis.enabled", "agent_runner", False, "Allow strong-model Synthesis"),
        FeatureFlagDefinition("agent_runner.cli_polling.enabled", "agent_runner", False, "Allow supplemental CLI polling"),
    ),
)

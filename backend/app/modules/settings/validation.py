import re
from typing import Any
from uuid import UUID

from app.modules.settings.definitions import SettingDefinition, ValueType
from app.modules.settings.errors import SettingsError


_SECRET_FIELD = re.compile(
    r"(^|_)(token|password|secret|ciphertext|private_key|api_key|access_key)($|_)",
    re.IGNORECASE,
)


def _find_secret_field(value: Any, path: str = "value") -> str | None:
    if isinstance(value, dict):
        for key, item in value.items():
            field_path = f"{path}.{key}"
            if _SECRET_FIELD.search(str(key)):
                return field_path
            found = _find_secret_field(item, field_path)
            if found:
                return found
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found = _find_secret_field(item, f"{path}[{index}]")
            if found:
                return found
    return None


def _invalid(definition: SettingDefinition, message: str) -> SettingsError:
    return SettingsError(
        400,
        "setting.schema_violation",
        message,
        errors=[{"field": "value", "code": "invalid_value", "message": message}],
    )


def validate_value(definition: SettingDefinition, value: Any) -> Any:
    secret_field = _find_secret_field(value)
    if secret_field:
        raise SettingsError(
            400,
            "setting.secret_forbidden",
            f"Secret material is not allowed in generic Settings: {secret_field}",
            errors=[{"field": secret_field, "code": "secret_forbidden", "message": "Use a dedicated Credential resource"}],
        )
    if definition.read_only and value != definition.default:
        raise SettingsError(400, "setting.read_only", f"Setting {definition.key} is read-only")

    if definition.value_type is ValueType.BOOLEAN:
        if type(value) is not bool:
            raise _invalid(definition, f"{definition.key} must be a boolean")
        return value
    if definition.value_type is ValueType.INTEGER:
        if type(value) is not int:
            raise _invalid(definition, f"{definition.key} must be an integer")
        if definition.minimum is not None and value < definition.minimum:
            raise _invalid(definition, f"{definition.key} must be at least {definition.minimum}")
        return value
    if definition.value_type is ValueType.DURATION:
        if type(value) is not int or value < 0:
            raise _invalid(definition, f"{definition.key} must be non-negative integer seconds")
        if definition.minimum is not None and value < definition.minimum:
            raise _invalid(definition, f"{definition.key} must be at least {definition.minimum} seconds")
        return value
    if definition.value_type is ValueType.STRING:
        if not isinstance(value, str):
            raise _invalid(definition, f"{definition.key} must be a string")
        return value
    if definition.value_type is ValueType.ENUM:
        if value not in definition.allowed_values:
            raise _invalid(definition, f"{definition.key} must be one of {', '.join(map(str, definition.allowed_values))}")
        return value
    if definition.value_type is ValueType.OBJECT:
        if not isinstance(value, dict):
            raise _invalid(definition, f"{definition.key} must be an object")
        return value
    if definition.value_type is ValueType.RESOURCE_REFERENCE:
        if not isinstance(value, dict) or set(value) != {"resource_type", "id"}:
            raise _invalid(definition, f"{definition.key} must contain resource_type and id")
        if not isinstance(value["resource_type"], str) or not value["resource_type"]:
            raise _invalid(definition, f"{definition.key}.resource_type must be a non-empty string")
        try:
            UUID(str(value["id"]))
        except (ValueError, TypeError, AttributeError) as exc:
            raise _invalid(definition, f"{definition.key}.id must be a UUID") from exc
        return value
    raise _invalid(definition, f"Unsupported value type: {definition.value_type}")

import hashlib
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, delete, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.settings.definitions import REGISTRY, FeatureFlagDefinition, SettingDefinition
from app.modules.settings.errors import SettingsError
from app.modules.settings.validation import validate_value


EXECUTION_GATE_LOCK_NAMESPACE = 0x4E455841
EXECUTION_GATE_LOCK_ID = 2


def _lock_execution_gates(connection) -> None:
    connection.execute(text(
        "SELECT pg_advisory_xact_lock(:namespace, :lock_id)"
    ), {"namespace": EXECUTION_GATE_LOCK_NAMESPACE, "lock_id": EXECUTION_GATE_LOCK_ID})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _etag(
    scope: str,
    workspace_id: str | None,
    key: str,
    value: Any,
    schema_version: int,
    row_id: str | None,
    updated_at: datetime | None,
) -> str:
    payload = {
        "scope": scope,
        "workspace_id": workspace_id,
        "key": key,
        "value": value,
        "schema_version": schema_version,
        "row_id": row_id or "definition",
        "updated_at": updated_at.isoformat() if updated_at else "definition",
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    return f'"{digest[:32]}"'


def _authorize(scope: str, actor_role: str, *, mutation: bool) -> None:
    if not mutation:
        return
    if scope == "global" and actor_role != "owner":
        raise SettingsError(403, "settings.forbidden", "Only Owner can mutate Global Settings")
    if scope == "workspace" and actor_role not in {"owner", "admin"}:
        raise SettingsError(403, "settings.forbidden", "Owner or Admin can mutate Workspace Settings")


class SettingsService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list_definitions(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "settings": [
                {
                    "key": definition.key,
                    "namespace": definition.namespace,
                    "scope": definition.scope,
                    "value_type": definition.value_type.value,
                    "default": definition.default,
                    "description": definition.description,
                    "sensitivity": definition.sensitivity.value,
                    "restart_required": definition.restart_required,
                    "read_only": definition.read_only,
                    "schema_version": definition.schema_version,
                    "allowed_values": list(definition.allowed_values),
                    "inherits_global": definition.inherits_global,
                }
                for definition in REGISTRY.settings
            ],
            "feature_flags": [
                {
                    "code": definition.code,
                    "namespace": definition.namespace,
                    "default": definition.default,
                    "description": definition.description,
                    "schema_version": definition.schema_version,
                }
                for definition in REGISTRY.flags
            ],
        }

    def _workspace_exists(self, connection, workspace_id: str) -> None:
        if connection.execute(
            select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)
        ).first() is None:
            raise SettingsError(404, "settings.not_found", "Workspace not found")

    def _setting_row(self, connection, definition: SettingDefinition, workspace_id: str | None, *, lock: bool = False):
        statement = select(domain.settings).where(
            and_(
                domain.settings.c.scope == definition.scope,
                domain.settings.c.key == definition.key,
                domain.settings.c.workspace_id == workspace_id,
            )
        )
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    def _validated_setting_row(self, row, definition: SettingDefinition) -> None:
        if row["schema_version"] != definition.schema_version:
            raise SettingsError(
                409,
                "setting.schema_incompatible",
                f"Stored Setting {definition.key} uses schema version {row['schema_version']}",
            )
        try:
            validate_value(definition, row["value"])
        except SettingsError as exc:
            raise SettingsError(
                409,
                "setting.schema_incompatible",
                f"Stored Setting {definition.key} is incompatible: {exc.detail}",
            ) from exc

    def _setting_state(self, connection, definition: SettingDefinition, workspace_id: str | None) -> dict[str, Any]:
        row = self._setting_row(connection, definition, workspace_id)
        if row is not None:
            self._validated_setting_row(row, definition)
            return {
                "key": definition.key,
                "effective_value": row["value"],
                "source": definition.scope,
                "schema_version": row["schema_version"],
                "is_override": True,
                "etag": _etag(
                    definition.scope, workspace_id, definition.key, row["value"],
                    row["schema_version"], str(row["id"]), row["updated_at"],
                ),
            }

        if definition.scope == "workspace" and definition.inherits_global:
            global_definition = REGISTRY.get_setting(definition.key, "global")
            global_row = self._setting_row(connection, global_definition, None)
            if global_row is not None:
                self._validated_setting_row(global_row, global_definition)
                return {
                    "key": definition.key,
                    "effective_value": global_row["value"],
                    "source": "global",
                    "schema_version": global_row["schema_version"],
                    "is_override": True,
                    "etag": _etag(
                        "global", None, definition.key, global_row["value"],
                        global_row["schema_version"], str(global_row["id"]), global_row["updated_at"],
                    ),
                }

        default_value = definition.default
        default_schema_version = definition.schema_version
        if definition.scope == "workspace" and definition.inherits_global:
            global_definition = REGISTRY.get_setting(definition.key, "global")
            default_value = global_definition.default
            default_schema_version = global_definition.schema_version
        return {
            "key": definition.key,
            "effective_value": default_value,
            "source": "default",
            "schema_version": default_schema_version,
            "is_override": False,
            "etag": _etag(
                definition.scope, workspace_id, definition.key, default_value,
                default_schema_version, None, None,
            ),
        }

    def resolve_setting(self, key: str, workspace_id: str | None = None, actor_role: str = "member") -> dict[str, Any]:
        scope = "workspace" if workspace_id and (key, "workspace") in {(item.key, item.scope) for item in REGISTRY.settings} else "global"
        definition = REGISTRY.get_setting(key, scope)
        try:
            with self.engine.connect() as connection:
                if workspace_id and scope == "workspace":
                    self._workspace_exists(connection, workspace_id)
                return self._setting_state(connection, definition, workspace_id if scope == "workspace" else None)
        except SettingsError:
            raise
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

    def update_setting(
        self,
        scope: str,
        workspace_id: str | None,
        key: str,
        value: Any,
        if_match: str | None,
        actor_role: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        definition = REGISTRY.get_setting(key, scope)
        _authorize(scope, actor_role, mutation=True)
        if definition.read_only:
            raise SettingsError(400, "setting.read_only", f"Setting {key} is read-only")
        validated = validate_value(definition, value)
        if not if_match:
            raise SettingsError(428, "settings.precondition_required", "If-Match is required")
        if scope == "workspace" and not workspace_id:
            raise SettingsError(400, "setting.schema_violation", "workspace_id is required for Workspace scope")

        try:
            with self.engine.begin() as connection:
                if key == "platform.feature.agent_runner.enabled":
                    _lock_execution_gates(connection)
                if workspace_id:
                    self._workspace_exists(connection, workspace_id)
                row = self._setting_row(connection, definition, workspace_id, lock=True)
                current = self._setting_state(connection, definition, workspace_id)
                if current["etag"] != if_match:
                    raise SettingsError(409, "settings.version_conflict", "If-Match does not match current Setting state")
                before = row["value"] if row else None
                now = _now()
                if row is None:
                    connection.execute(insert(domain.settings).values(
                        id=uuid4(), scope=scope, workspace_id=workspace_id, key=key,
                        value=validated, schema_version=definition.schema_version,
                        created_at=now, updated_at=now,
                    ))
                else:
                    connection.execute(update(domain.settings).where(domain.settings.c.id == row["id"]).values(
                        value=validated, schema_version=definition.schema_version, updated_at=now,
                    ))
                self._write_audit(
                    connection, "settings.setting.update", "setting", key, workspace_id,
                    before, validated, request_id,
                )
            return self.resolve_setting(key, workspace_id, actor_role)
        except SettingsError:
            raise
        except IntegrityError as exc:
            raise SettingsError(409, "settings.version_conflict", "Concurrent Setting update conflicted") from exc
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

    def delete_setting(
        self,
        scope: str,
        workspace_id: str | None,
        key: str,
        if_match: str | None,
        actor_role: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        definition = REGISTRY.get_setting(key, scope)
        _authorize(scope, actor_role, mutation=True)
        if not if_match:
            raise SettingsError(428, "settings.precondition_required", "If-Match is required")
        try:
            with self.engine.begin() as connection:
                if key == "platform.feature.agent_runner.enabled":
                    _lock_execution_gates(connection)
                if workspace_id:
                    self._workspace_exists(connection, workspace_id)
                row = self._setting_row(connection, definition, workspace_id, lock=True)
                if row is None:
                    raise SettingsError(404, "settings.not_found", "Setting override not found")
                current_etag = _etag(
                    scope, workspace_id, key, row["value"], row["schema_version"], str(row["id"]), row["updated_at"],
                )
                if current_etag != if_match:
                    raise SettingsError(409, "settings.version_conflict", "If-Match does not match current Setting state")
                connection.execute(delete(domain.settings).where(domain.settings.c.id == row["id"]))
                self._write_audit(
                    connection, "settings.setting.delete", "setting", key, workspace_id,
                    row["value"], None, request_id,
                )
            return self.resolve_setting(key, workspace_id, actor_role)
        except SettingsError:
            raise
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

    def _flag_row(self, connection, definition: FeatureFlagDefinition, workspace_id: str | None, *, lock: bool = False):
        statement = select(domain.feature_flags).where(
            and_(
                domain.feature_flags.c.scope == ("workspace" if workspace_id else "global"),
                domain.feature_flags.c.code == definition.code,
                domain.feature_flags.c.workspace_id == workspace_id,
            )
        )
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    def _flag_state(self, connection, definition: FeatureFlagDefinition, workspace_id: str | None) -> dict[str, Any]:
        row = self._flag_row(connection, definition, workspace_id)
        if row is not None:
            return {
                "code": definition.code,
                "effective_value": row["enabled"],
                "source": "workspace" if workspace_id else "global",
                "schema_version": definition.schema_version,
                "is_override": True,
                "etag": _etag(
                    "workspace" if workspace_id else "global", workspace_id, definition.code,
                    row["enabled"], definition.schema_version, str(row["id"]), row["updated_at"],
                ),
            }
        if workspace_id:
            global_row = self._flag_row(connection, definition, None)
            if global_row is not None:
                return {
                    "code": definition.code,
                    "effective_value": global_row["enabled"],
                    "source": "global",
                    "schema_version": definition.schema_version,
                    "is_override": True,
                    "etag": _etag(
                        "global", None, definition.code, global_row["enabled"],
                        definition.schema_version, str(global_row["id"]), global_row["updated_at"],
                    ),
                }
        return {
            "code": definition.code,
            "effective_value": definition.default,
            "source": "default",
            "schema_version": definition.schema_version,
            "is_override": False,
            "etag": _etag(
                "workspace" if workspace_id else "global", workspace_id, definition.code,
                definition.default, definition.schema_version, None, None,
            ),
        }

    def resolve_flag(self, code: str, workspace_id: str | None = None, actor_role: str = "member") -> dict[str, Any]:
        definition = REGISTRY.get_flag(code)
        try:
            with self.engine.connect() as connection:
                if workspace_id:
                    self._workspace_exists(connection, workspace_id)
                return self._flag_state(connection, definition, workspace_id)
        except SettingsError:
            raise
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

    def list_flags(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        return [self.resolve_flag(definition.code, workspace_id, "member") for definition in REGISTRY.flags]

    def set_flag(
        self,
        scope: str,
        workspace_id: str | None,
        code: str,
        enabled: bool,
        reason: str,
        if_match: str | None,
        actor_role: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        definition = REGISTRY.get_flag(code)
        _authorize(scope, actor_role, mutation=True)
        if type(enabled) is not bool:
            raise SettingsError(400, "feature_flag.schema_violation", "Feature Flag value must be boolean")
        if not reason or not reason.strip():
            raise SettingsError(400, "feature_flag.reason_required", "A non-empty reason is required")
        if not if_match:
            raise SettingsError(428, "settings.precondition_required", "If-Match is required")
        if scope == "workspace" and not workspace_id:
            raise SettingsError(400, "feature_flag.schema_violation", "workspace_id is required for Workspace scope")
        try:
            with self.engine.begin() as connection:
                if code in {"agent_runner.review.enabled", "agent_runner.synthesis.enabled"}:
                    _lock_execution_gates(connection)
                if workspace_id:
                    self._workspace_exists(connection, workspace_id)
                row = self._flag_row(connection, definition, workspace_id, lock=True)
                current = self._flag_state(connection, definition, workspace_id)
                if current["etag"] != if_match:
                    raise SettingsError(409, "settings.version_conflict", "If-Match does not match current Feature Flag state")
                before = row["enabled"] if row else None
                now = _now()
                if row is None:
                    connection.execute(insert(domain.feature_flags).values(
                        id=uuid4(), scope=scope, workspace_id=workspace_id, code=code,
                        enabled=enabled, reason=reason.strip(), created_at=now, updated_at=now,
                    ))
                else:
                    connection.execute(update(domain.feature_flags).where(domain.feature_flags.c.id == row["id"]).values(
                        enabled=enabled, reason=reason.strip(), updated_at=now,
                    ))
                self._write_audit(
                    connection, "settings.feature_flag.update", "feature_flag", code, workspace_id,
                    before, enabled, request_id, reason=reason.strip(),
                )
            return self.resolve_flag(code, workspace_id, actor_role)
        except SettingsError:
            raise
        except IntegrityError as exc:
            raise SettingsError(409, "settings.version_conflict", "Concurrent Feature Flag update conflicted") from exc
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

    def _write_audit(
        self,
        connection,
        action: str,
        target_type: str,
        target_id: str,
        workspace_id: str | None,
        before: Any,
        after: Any,
        request_id: str | None,
        reason: str | None = None,
    ) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type="service", auth_method="api_key",
            request_id=request_id or str(uuid4()), action=action, target_type=target_type,
            target_id=target_id, before=before, after=after,
            metadata={"reason": reason} if reason else {},
            security_class="standard",
        ))

    def snapshot(
        self,
        workspace_id: str,
        keys: list[str] | None = None,
        flag_codes: list[str] | None = None,
        actor_role: str = "member",
    ) -> dict[str, Any]:
        selected_keys = keys or [definition.key for definition in REGISTRY.settings if definition.scope == "workspace"]
        selected_flags = flag_codes or [definition.code for definition in REGISTRY.flags]
        try:
            with self.engine.connect() as connection:
                self._workspace_exists(connection, workspace_id)
                settings = []
                for key in selected_keys:
                    definition = REGISTRY.get_setting(key, "workspace") if (key, "workspace") in {(item.key, item.scope) for item in REGISTRY.settings} else REGISTRY.get_setting(key, "global")
                    settings.append(self._setting_state(connection, definition, workspace_id if definition.scope == "workspace" else None))
                flags = []
                for code in selected_flags:
                    definition = REGISTRY.get_flag(code)
                    flags.append(self._flag_state(connection, definition, workspace_id))
            return {
                "workspace_id": workspace_id,
                "settings": settings,
                "feature_flags": flags,
                "created_at": _now().isoformat(),
            }
        except SettingsError:
            raise
        except SQLAlchemyError as exc:
            raise SettingsError(503, "settings.unavailable", "PostgreSQL Runtime storage is unavailable") from exc

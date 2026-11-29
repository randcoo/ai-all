import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain


class ModelProfileError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": "Model Profile error",
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }


def validate_parameters(parameters: dict[str, Any]) -> dict[str, Any]:
    allowed = {"temperature", "max_turns", "reasoning_effort", "tool_policy"}
    if not isinstance(parameters, dict) or set(parameters) - allowed:
        raise ModelProfileError(400, "model_profile.parameter_invalid", "Unsupported model parameter")
    if "temperature" in parameters:
        value = parameters["temperature"]
        if type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 2:
            raise ModelProfileError(400, "model_profile.parameter_invalid", "temperature must be between 0 and 2")
    if "max_turns" in parameters:
        value = parameters["max_turns"]
        if type(value) is not int or not 1 <= value <= 100:
            raise ModelProfileError(400, "model_profile.parameter_invalid", "max_turns must be an integer from 1 to 100")
    if "reasoning_effort" in parameters and parameters["reasoning_effort"] not in {"low", "medium", "high"}:
        raise ModelProfileError(400, "model_profile.parameter_invalid", "reasoning_effort is invalid")
    if "tool_policy" in parameters and parameters["tool_policy"] != "read_only":
        raise ModelProfileError(400, "model_profile.parameter_invalid", "tool_policy must be read_only")
    return dict(parameters)


def profile_etag(row) -> str:
    payload = {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "provider_code": row["provider_code"],
        "name": row["name"],
        "model_id": row["model_id"],
        "parameters": row["parameters"],
        "is_default": row["is_default"],
        "deleted_at": row["deleted_at"].isoformat() if isinstance(row["deleted_at"], datetime) else row["deleted_at"],
        "updated_at": row["updated_at"].isoformat() if isinstance(row["updated_at"], datetime) else row["updated_at"],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    return f'"{digest[:32]}"'


class ModelProfileService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _workspace(self, connection, workspace_id: str) -> None:
        if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
            raise ModelProfileError(404, "model_profile.workspace_not_found", "Workspace not found")

    def _provider(self, connection, provider_code: str) -> None:
        if connection.execute(select(domain.provider_catalog.c.code).where(
            domain.provider_catalog.c.code == provider_code,
            domain.provider_catalog.c.enabled.is_(True),
        )).first() is None:
            raise ModelProfileError(404, "model_profile.provider_not_found", "Provider is unknown or disabled")

    def _metadata(self, row) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "workspace_id": str(row["workspace_id"]),
            "provider": row["provider_code"],
            "name": row["name"],
            "model_id": row["model_id"],
            "parameters": row["parameters"],
            "is_default": row["is_default"],
            "etag": profile_etag(row),
            "created_at": row["created_at"].isoformat(),
            "updated_at": row["updated_at"].isoformat(),
            "deleted_at": row["deleted_at"].isoformat() if row["deleted_at"] else None,
        }

    def _audit(self, connection, action: str, profile_id: str, workspace_id: str, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type="service", auth_method="api_key",
            request_id=(metadata or {}).get("request_id") or str(uuid4()), action=action,
            target_type="model_profile", target_id=profile_id,
            metadata={"workspace_id": workspace_id, **(metadata or {})}, security_class="standard",
        ))

    def create(
        self,
        workspace_id: str,
        provider_code: str,
        name: str,
        model_id: str,
        parameters: dict[str, Any] | None = None,
        is_default: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not name or not model_id:
            raise ModelProfileError(400, "model_profile.name_invalid", "name and model_id are required")
        validated = validate_parameters(parameters or {})
        profile_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                self._provider(connection, provider_code)
                if is_default:
                    connection.execute(update(domain.model_profiles).where(
                        domain.model_profiles.c.workspace_id == workspace_id,
                        domain.model_profiles.c.provider_code == provider_code,
                        domain.model_profiles.c.is_default.is_(True),
                        domain.model_profiles.c.deleted_at.is_(None),
                    ).values(is_default=False, updated_at=now))
                connection.execute(insert(domain.model_profiles).values(
                    id=profile_id, workspace_id=workspace_id, provider_code=provider_code,
                    name=name, model_id=model_id, parameters=validated, is_default=is_default,
                    created_at=now, updated_at=now,
                ))
                self._audit(connection, "model_profile.created", str(profile_id), workspace_id, {"request_id": request_id})
        except ModelProfileError:
            raise
        except IntegrityError as exc:
            raise ModelProfileError(409, "model_profile.name_conflict", "Model Profile name or default conflicts") from exc
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc
        return self.get(profile_id, workspace_id)

    def list(self, workspace_id: str, provider_code: str | None = None) -> list[dict[str, Any]]:
        statement = select(domain.model_profiles).where(
            domain.model_profiles.c.workspace_id == workspace_id,
            domain.model_profiles.c.deleted_at.is_(None),
        )
        if provider_code:
            statement = statement.where(domain.model_profiles.c.provider_code == provider_code)
        statement = statement.order_by(domain.model_profiles.c.provider_code, domain.model_profiles.c.name)
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                rows = connection.execute(statement).mappings().all()
            return [self._metadata(row) for row in rows]
        except ModelProfileError:
            raise
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc

    def _row(self, connection, profile_id: str, workspace_id: str, *, lock: bool = False, include_deleted: bool = False):
        statement = select(domain.model_profiles).where(
            domain.model_profiles.c.id == profile_id,
            domain.model_profiles.c.workspace_id == workspace_id,
        )
        if not include_deleted:
            statement = statement.where(domain.model_profiles.c.deleted_at.is_(None))
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    def get(self, profile_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._row(connection, profile_id, workspace_id)
        except ModelProfileError:
            raise
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc
        if row is None:
            raise ModelProfileError(404, "model_profile.not_found", "Model Profile not found")
        return self._metadata(row)

    def update(
        self,
        profile_id: str,
        workspace_id: str,
        if_match: str | None,
        name: str | None = None,
        model_id: str | None = None,
        parameters: dict[str, Any] | None = None,
        is_default: bool | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not if_match:
            raise ModelProfileError(428, "model_profile.precondition_required", "If-Match is required")
        validated = validate_parameters(parameters) if parameters is not None else None
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._row(connection, profile_id, workspace_id, lock=True)
                if row is None:
                    raise ModelProfileError(404, "model_profile.not_found", "Model Profile not found")
                if profile_etag(row) != if_match:
                    raise ModelProfileError(409, "model_profile.version_conflict", "If-Match does not match current Model Profile")
                values = {"updated_at": now}
                if name is not None:
                    if not name:
                        raise ModelProfileError(400, "model_profile.name_invalid", "name cannot be empty")
                    values["name"] = name
                if model_id is not None:
                    if not model_id:
                        raise ModelProfileError(400, "model_profile.name_invalid", "model_id cannot be empty")
                    values["model_id"] = model_id
                if validated is not None:
                    values["parameters"] = validated
                if is_default is True:
                    connection.execute(update(domain.model_profiles).where(
                        domain.model_profiles.c.workspace_id == workspace_id,
                        domain.model_profiles.c.provider_code == row["provider_code"],
                        domain.model_profiles.c.is_default.is_(True),
                        domain.model_profiles.c.id != profile_id,
                        domain.model_profiles.c.deleted_at.is_(None),
                    ).values(is_default=False, updated_at=now))
                    values["is_default"] = True
                elif is_default is False:
                    values["is_default"] = False
                connection.execute(update(domain.model_profiles).where(domain.model_profiles.c.id == profile_id).values(**values))
                self._audit(connection, "model_profile.updated", profile_id, workspace_id, {"request_id": request_id})
        except ModelProfileError:
            raise
        except IntegrityError as exc:
            raise ModelProfileError(409, "model_profile.name_conflict", "Model Profile name or default conflicts") from exc
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc
        return self.get(profile_id, workspace_id)

    def set_default(self, profile_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        return self.update(profile_id, workspace_id, if_match, is_default=True, request_id=request_id)

    def delete(self, profile_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> None:
        if not if_match:
            raise ModelProfileError(428, "model_profile.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._row(connection, profile_id, workspace_id, lock=True)
                if row is None:
                    raise ModelProfileError(404, "model_profile.not_found", "Model Profile not found")
                if profile_etag(row) != if_match:
                    raise ModelProfileError(409, "model_profile.version_conflict", "If-Match does not match current Model Profile")
                connection.execute(update(domain.model_profiles).where(domain.model_profiles.c.id == profile_id).values(
                    deleted_at=now, is_default=False, updated_at=now,
                ))
                self._audit(connection, "model_profile.deleted", profile_id, workspace_id, {"request_id": request_id})
        except ModelProfileError:
            raise
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc

    def snapshot(self, profile_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._row(connection, profile_id, workspace_id, include_deleted=True)
        except ModelProfileError:
            raise
        except SQLAlchemyError as exc:
            raise ModelProfileError(503, "model_profile.storage_unavailable", "Model Profile storage is unavailable") from exc
        if row is None:
            raise ModelProfileError(404, "model_profile.not_found", "Model Profile not found")
        return {
            "model_profile_id": str(row["id"]),
            "workspace_id": str(row["workspace_id"]),
            "provider_code": row["provider_code"],
            "model_id": row["model_id"],
            "parameters": validate_parameters(row["parameters"]),
            "is_default": row["is_default"],
        }

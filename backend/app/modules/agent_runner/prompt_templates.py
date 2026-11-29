from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain


_PLACEHOLDER = re.compile(r"{{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*}}")
_KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MANIFEST_FIELDS = {"kind", "schema_version", "key", "version", "status", "variables", "content"}
_VARIABLE_FIELDS = {"type", "required", "description"}


class PromptTemplateError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": "Prompt Template error",
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_checksum(manifest: dict[str, Any]) -> str:
    payload = {key: value for key, value in manifest.items() if key != "status"}
    return "sha256:" + hashlib.sha256(_canonical_json(payload).encode()).hexdigest()


def validate_manifest(
    manifest: dict[str, Any],
    *,
    expected_key: str | None = None,
    expected_version: int | None = None,
    expected_status: str | None = None,
) -> dict[str, Any]:
    if not isinstance(manifest, dict) or set(manifest) != _MANIFEST_FIELDS:
        raise PromptTemplateError(400, "prompt_template.schema_violation", "Manifest fields are invalid")
    if manifest["kind"] != "PromptTemplate" or manifest["schema_version"] != 1:
        raise PromptTemplateError(400, "prompt_template.schema_violation", "Manifest kind or schema version is invalid")
    if not isinstance(manifest["key"], str) or not _KEY.fullmatch(manifest["key"]):
        raise PromptTemplateError(400, "prompt_template.key_invalid", "Manifest key is invalid")
    if type(manifest["version"]) is not int or manifest["version"] < 1:
        raise PromptTemplateError(400, "prompt_template.version_invalid", "Manifest version must be a positive integer")
    if manifest["status"] not in {"draft", "published", "archived"}:
        raise PromptTemplateError(400, "prompt_template.status_invalid", "Manifest status is invalid")
    if expected_key is not None and manifest["key"] != expected_key:
        raise PromptTemplateError(400, "prompt_template.key_mismatch", "Manifest key does not match the Template")
    if expected_version is not None and manifest["version"] != expected_version:
        raise PromptTemplateError(400, "prompt_template.version_mismatch", "Manifest version does not match the row")
    if expected_status is not None and manifest["status"] != expected_status:
        raise PromptTemplateError(400, "prompt_template.status_mismatch", "Manifest status does not match the row")
    variables = manifest["variables"]
    if not isinstance(variables, dict) or len(variables) > 64:
        raise PromptTemplateError(400, "prompt_template.variables_invalid", "Variables must be an object with at most 64 entries")
    for name, definition in variables.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", name):
            raise PromptTemplateError(400, "prompt_template.variables_invalid", "Variable name is invalid")
        if not isinstance(definition, dict) or set(definition) - _VARIABLE_FIELDS or "type" not in definition or "required" not in definition:
            raise PromptTemplateError(400, "prompt_template.variables_invalid", "Variable definition is invalid")
        if definition["type"] not in {"string", "integer", "number", "boolean"} or type(definition["required"]) is not bool:
            raise PromptTemplateError(400, "prompt_template.variables_invalid", "Variable type or required flag is invalid")
        if "description" in definition and not isinstance(definition["description"], str):
            raise PromptTemplateError(400, "prompt_template.variables_invalid", "Variable description must be a string")
    if not isinstance(manifest["content"], str) or not manifest["content"]:
        raise PromptTemplateError(400, "prompt_template.content_invalid", "Prompt content must be a non-empty string")
    for name in _PLACEHOLDER.findall(manifest["content"]):
        if name not in variables:
            raise PromptTemplateError(400, "prompt_template.undeclared_variable", f"Prompt references undeclared variable {name}")
    return copy.deepcopy(manifest)


def _render_value(value: Any, variable_type: str) -> str:
    if variable_type == "string" and isinstance(value, str):
        return value
    if variable_type == "integer" and type(value) is int:
        return str(value)
    if variable_type == "number" and type(value) in {int, float} and math.isfinite(value):
        return str(value)
    if variable_type == "boolean" and type(value) is bool:
        return "true" if value else "false"
    raise PromptTemplateError(400, "prompt_template.type_mismatch", f"Runtime value does not match {variable_type}")


def render_prompt(manifest: dict[str, Any], variables: dict[str, Any]) -> str:
    resolved: dict[str, str] = {}
    for name, definition in manifest["variables"].items():
        if name not in variables:
            if definition["required"]:
                raise PromptTemplateError(400, "prompt_template.missing_value", f"Required variable {name} is missing")
            resolved[name] = ""
        else:
            resolved[name] = _render_value(variables[name], definition["type"])
    return _PLACEHOLDER.sub(lambda match: resolved[match.group(1)], manifest["content"])


def _template_etag(row) -> str:
    payload = {
        "id": str(row["id"]), "workspace_id": str(row["workspace_id"]), "key": row["key"],
        "name": row["name"], "description": row["description"], "enabled": row["enabled"],
        "deleted_at": row["deleted_at"].isoformat() if row["deleted_at"] else None,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }
    return f'"{hashlib.sha256(_canonical_json(payload).encode()).hexdigest()[:32]}"'


def _version_etag(row) -> str:
    payload = {
        "id": str(row["id"]), "template_id": str(row["template_id"]), "version": row["version"],
        "status": row["status"], "manifest": row["manifest"], "checksum": row["checksum"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "published_at": row["published_at"].isoformat() if row["published_at"] else None,
        "archived_at": row["archived_at"].isoformat() if row["archived_at"] else None,
    }
    return f'"{hashlib.sha256(_canonical_json(payload).encode()).hexdigest()[:32]}"'


class PromptTemplateService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _workspace(self, connection, workspace_id: str) -> None:
        if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
            raise PromptTemplateError(404, "prompt_template.workspace_not_found", "Workspace not found")

    def _audit(self, connection, action: str, template_id: str, workspace_id: str, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type="service", auth_method="api_key",
            request_id=(metadata or {}).get("request_id") or str(uuid4()), action=action,
            target_type="prompt_template", target_id=template_id,
            metadata={"workspace_id": workspace_id, **(metadata or {})}, security_class="standard",
        ))

    def _template_metadata(self, row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "workspace_id": str(row["workspace_id"]), "key": row["key"],
            "name": row["name"], "description": row["description"], "enabled": row["enabled"],
            "etag": _template_etag(row), "created_at": row["created_at"].isoformat(),
            "updated_at": row["updated_at"].isoformat(),
            "deleted_at": row["deleted_at"].isoformat() if row["deleted_at"] else None,
        }

    def _version_metadata(self, row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "template_id": str(row["template_id"]), "version": row["version"],
            "status": row["status"], "manifest": row["manifest"], "checksum": row["checksum"],
            "etag": _version_etag(row), "created_at": row["created_at"].isoformat(),
            "published_at": row["published_at"].isoformat() if row["published_at"] else None,
            "archived_at": row["archived_at"].isoformat() if row["archived_at"] else None,
        }

    def create(self, workspace_id: str, key: str, name: str, description: str, manifest: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
        if not name or not description:
            raise PromptTemplateError(400, "prompt_template.name_invalid", "name and description are required")
        validated = validate_manifest(manifest, expected_key=key, expected_version=1, expected_status="draft")
        template_id = uuid4()
        version_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                connection.execute(insert(domain.prompt_templates).values(
                    id=template_id, workspace_id=workspace_id, key=key, name=name,
                    description=description, enabled=True, created_at=now, updated_at=now,
                ))
                connection.execute(insert(domain.prompt_template_versions).values(
                    id=version_id, template_id=template_id, version=1, status="draft",
                    manifest=validated, checksum=canonical_checksum(validated), created_at=now,
                ))
                self._audit(connection, "prompt_template.created", str(template_id), workspace_id, {"request_id": request_id, "version": 1})
        except PromptTemplateError:
            raise
        except IntegrityError as exc:
            raise PromptTemplateError(409, "prompt_template.key_conflict", "Prompt Template key already exists") from exc
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        return self.get(template_id, workspace_id)

    def list(self, workspace_id: str) -> list[dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                rows = connection.execute(select(domain.prompt_templates).where(
                    domain.prompt_templates.c.workspace_id == workspace_id,
                    domain.prompt_templates.c.deleted_at.is_(None),
                ).order_by(domain.prompt_templates.c.key)).mappings().all()
            return [self._template_metadata(row) for row in rows]
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc

    def _template(self, connection, template_id: str, workspace_id: str, *, lock: bool = False, include_deleted: bool = False):
        statement = select(domain.prompt_templates).where(
            domain.prompt_templates.c.id == template_id,
            domain.prompt_templates.c.workspace_id == workspace_id,
        )
        if not include_deleted:
            statement = statement.where(domain.prompt_templates.c.deleted_at.is_(None))
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    def _version(self, connection, version_id: str, workspace_id: str, *, lock: bool = False):
        statement = select(domain.prompt_template_versions).join(domain.prompt_templates).where(
            domain.prompt_template_versions.c.id == version_id,
            domain.prompt_templates.c.workspace_id == workspace_id,
        )
        if lock:
            statement = statement.with_for_update(of=domain.prompt_template_versions)
        return connection.execute(statement).mappings().first()

    def get(self, template_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._template(connection, template_id, workspace_id)
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        if row is None:
            raise PromptTemplateError(404, "prompt_template.not_found", "Prompt Template not found")
        return self._template_metadata(row)

    def get_version(self, version_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id)
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        if row is None:
            raise PromptTemplateError(404, "prompt_template.version_not_found", "Prompt Template version not found")
        return self._version_metadata(row)

    def list_versions(self, template_id: str, workspace_id: str) -> list[dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                if self._template(connection, template_id, workspace_id) is None:
                    raise PromptTemplateError(404, "prompt_template.not_found", "Prompt Template not found")
                rows = connection.execute(select(domain.prompt_template_versions).where(
                    domain.prompt_template_versions.c.template_id == template_id,
                ).order_by(domain.prompt_template_versions.c.version.desc())).mappings().all()
            return [self._version_metadata(row) for row in rows]
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc

    def create_draft(self, template_id: str, workspace_id: str, manifest: dict[str, Any], if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                template = self._template(connection, template_id, workspace_id, lock=True)
                if template is None:
                    raise PromptTemplateError(404, "prompt_template.not_found", "Prompt Template not found")
                if _template_etag(template) != if_match:
                    raise PromptTemplateError(409, "prompt_template.version_conflict", "If-Match does not match current Template")
                version = connection.execute(select(func.max(domain.prompt_template_versions.c.version)).where(
                    domain.prompt_template_versions.c.template_id == template_id,
                )).scalar() or 0
                version += 1
                version_id = uuid4()
                validated = validate_manifest(manifest, expected_key=template["key"], expected_version=version, expected_status="draft")
                connection.execute(insert(domain.prompt_template_versions).values(
                    id=version_id, template_id=template_id, version=version, status="draft",
                    manifest=validated, checksum=canonical_checksum(validated), created_at=now,
                ))
                connection.execute(update(domain.prompt_templates).where(domain.prompt_templates.c.id == template_id).values(updated_at=now))
                self._audit(connection, "prompt_template.draft_created", template_id, workspace_id, {"request_id": request_id, "version": version})
        except PromptTemplateError:
            raise
        except IntegrityError as exc:
            raise PromptTemplateError(409, "prompt_template.version_conflict", "Concurrent draft creation conflicted") from exc
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def update_draft(self, version_id: str, workspace_id: str, manifest: dict[str, Any], if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise PromptTemplateError(404, "prompt_template.version_not_found", "Prompt Template version not found")
                if _version_etag(row) != if_match:
                    raise PromptTemplateError(409, "prompt_template.version_conflict", "If-Match does not match current version")
                if row["status"] != "draft":
                    raise PromptTemplateError(409, "prompt_template.version_immutable", "Only draft versions can be edited")
                validated = validate_manifest(manifest, expected_key=row["manifest"]["key"], expected_version=row["version"], expected_status="draft")
                connection.execute(update(domain.prompt_template_versions).where(domain.prompt_template_versions.c.id == version_id).values(
                    manifest=validated, checksum=canonical_checksum(validated),
                ))
                self._audit(connection, "prompt_template.draft_updated", str(row["template_id"]), workspace_id, {"request_id": request_id, "version": row["version"]})
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def publish(self, version_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise PromptTemplateError(404, "prompt_template.version_not_found", "Prompt Template version not found")
                if _version_etag(row) != if_match:
                    raise PromptTemplateError(409, "prompt_template.version_conflict", "If-Match does not match current version")
                if row["status"] != "draft":
                    raise PromptTemplateError(409, "prompt_template.version_immutable", "Only draft versions can be published")
                published_manifest = {**row["manifest"], "status": "published"}
                connection.execute(update(domain.prompt_template_versions).where(
                    domain.prompt_template_versions.c.template_id == row["template_id"],
                    domain.prompt_template_versions.c.status == "published",
                ).values(
                    status="archived",
                    archived_at=now,
                    manifest=text("jsonb_set(manifest, '{status}'::text[], '\"archived\"'::jsonb)"),
                ))
                connection.execute(update(domain.prompt_template_versions).where(domain.prompt_template_versions.c.id == version_id).values(
                    status="published", manifest=published_manifest, published_at=now,
                ))
                self._audit(connection, "prompt_template.published", str(row["template_id"]), workspace_id, {"request_id": request_id, "version": row["version"], "checksum": row["checksum"]})
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def archive(self, version_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise PromptTemplateError(404, "prompt_template.version_not_found", "Prompt Template version not found")
                if _version_etag(row) != if_match:
                    raise PromptTemplateError(409, "prompt_template.version_conflict", "If-Match does not match current version")
                if row["status"] != "published":
                    raise PromptTemplateError(409, "prompt_template.version_immutable", "Only published versions can be archived")
                archived_manifest = {**row["manifest"], "status": "archived"}
                connection.execute(update(domain.prompt_template_versions).where(domain.prompt_template_versions.c.id == version_id).values(
                    status="archived", manifest=archived_manifest, archived_at=now,
                ))
                self._audit(connection, "prompt_template.archived", str(row["template_id"]), workspace_id, {"request_id": request_id, "version": row["version"]})
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def delete(self, template_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> None:
        if not if_match:
            raise PromptTemplateError(428, "prompt_template.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._template(connection, template_id, workspace_id, lock=True)
                if row is None:
                    raise PromptTemplateError(404, "prompt_template.not_found", "Prompt Template not found")
                if _template_etag(row) != if_match:
                    raise PromptTemplateError(409, "prompt_template.version_conflict", "If-Match does not match current Template")
                connection.execute(update(domain.prompt_templates).where(domain.prompt_templates.c.id == template_id).values(
                    deleted_at=now, enabled=False, updated_at=now,
                ))
                self._audit(connection, "prompt_template.deleted", template_id, workspace_id, {"request_id": request_id})
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc

    def snapshot(self, version_id: str, workspace_id: str, variables: dict[str, Any]) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id)
        except PromptTemplateError:
            raise
        except SQLAlchemyError as exc:
            raise PromptTemplateError(503, "prompt_template.storage_unavailable", "Prompt Template storage is unavailable") from exc
        if row is None or row["status"] != "published":
            raise PromptTemplateError(404, "prompt_template.published_version_not_found", "Published Prompt Template version not found")
        rendered = render_prompt(row["manifest"], variables)
        return {
            "prompt_version_id": str(row["id"]),
            "key": row["manifest"]["key"],
            "version": row["version"],
            "checksum": row["checksum"],
            "manifest": row["manifest"],
            "resolved_variables": variables,
            "rendered_content_hash": "sha256:" + hashlib.sha256(rendered.encode()).hexdigest(),
        }

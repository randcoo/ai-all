from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.skill_errors import SkillBundleError
from app.modules.agent_runner.skill_git_source import GitSourceInstaller, validate_git_source


_KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_MANIFEST_FIELDS = {
    "kind", "schema_version", "key", "version", "status", "skills", "tools",
    "mcp_servers", "provider_adaptations", "compatibility",
}
_QODER_ADAPTATION = {"tool_policy": "read_grep_glob_allowlist", "structured_output": "embedded_schema", "session_mode": "no_persistence"}
_CODEX_ADAPTATION = {"permission_profile": "nexa-review", "sandbox": "read-only", "approval_policy": "never", "structured_output": "output_schema", "session_mode": "ephemeral"}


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
        raise SkillBundleError(400, "skill_bundle.schema_violation", "Manifest fields are invalid")
    if manifest["kind"] != "SkillBundle" or manifest["schema_version"] != 1:
        raise SkillBundleError(400, "skill_bundle.schema_violation", "Manifest kind or schema version is invalid")
    if not isinstance(manifest["key"], str) or not _KEY.fullmatch(manifest["key"]):
        raise SkillBundleError(400, "skill_bundle.key_invalid", "Manifest key is invalid")
    if type(manifest["version"]) is not int or manifest["version"] < 1:
        raise SkillBundleError(400, "skill_bundle.version_invalid", "Manifest version must be a positive integer")
    if manifest["status"] not in {"draft", "published", "archived"}:
        raise SkillBundleError(400, "skill_bundle.status_invalid", "Manifest status is invalid")
    if expected_key is not None and manifest["key"] != expected_key:
        raise SkillBundleError(400, "skill_bundle.key_mismatch", "Manifest key does not match the Bundle")
    if expected_version is not None and manifest["version"] != expected_version:
        raise SkillBundleError(400, "skill_bundle.version_mismatch", "Manifest version does not match the row")
    if expected_status is not None and manifest["status"] != expected_status:
        raise SkillBundleError(400, "skill_bundle.status_mismatch", "Manifest status does not match the row")

    skills = manifest["skills"]
    if not isinstance(skills, list) or not 1 <= len(skills) <= 32:
        raise SkillBundleError(400, "skill_bundle.skills_invalid", "skills must contain 1–32 entries")
    for skill in skills:
        if not isinstance(skill, dict) or set(skill) != {"name", "entry", "invocation"}:
            raise SkillBundleError(400, "skill_bundle.skills_invalid", "Skill entry fields are invalid")
        if not isinstance(skill["name"], str) or not _KEY.fullmatch(skill["name"]):
            raise SkillBundleError(400, "skill_bundle.skills_invalid", "Skill name is invalid")
        entry = skill["entry"]
        if not isinstance(entry, str) or not entry or entry.startswith("/") or ".." in Path(entry).parts:
            raise SkillBundleError(400, "skill_bundle.entry_invalid", "Skill entry must be a safe relative path")
        if skill["invocation"] not in {"automatic", "explicit"}:
            raise SkillBundleError(400, "skill_bundle.skills_invalid", "Skill invocation is invalid")

    tools = manifest["tools"]
    if not isinstance(tools, dict) or set(tools) != {"mode", "allow"} or tools["mode"] != "allowlist":
        raise SkillBundleError(400, "skill_bundle.tool_mode", "Tool policy must be allowlist-only")
    if not isinstance(tools["allow"], list) or not tools["allow"] or any(not isinstance(tool, str) for tool in tools["allow"]) or len(set(tools["allow"])) != len(tools["allow"]):
        raise SkillBundleError(400, "skill_bundle.tool_policy", "Tool allowlist must be non-empty and unique")
    for tool in tools["allow"]:
        if tool not in {"Read", "Grep", "Glob"}:
            raise SkillBundleError(400, "skill_bundle.tool_forbidden", f"Tool {tool} is outside read-only policy")

    mcp = manifest["mcp_servers"]
    if not isinstance(mcp, dict) or set(mcp) != {"mode", "allow"} or mcp["mode"] != "allowlist":
        raise SkillBundleError(400, "skill_bundle.mcp_mode", "MCP policy must be allowlist-only")
    if not isinstance(mcp["allow"], list) or len(mcp["allow"]) > 16:
        raise SkillBundleError(400, "skill_bundle.mcp_policy", "MCP allowlist is invalid")
    for server in mcp["allow"]:
        if not isinstance(server, dict) or set(server) != {"id", "trust", "enabled"}:
            raise SkillBundleError(400, "skill_bundle.mcp_policy", "MCP server fields are invalid")
        if not isinstance(server["id"], str) or not _KEY.fullmatch(server["id"]) or type(server["enabled"]) is not bool:
            raise SkillBundleError(400, "skill_bundle.mcp_policy", "MCP server id/enabled is invalid")
        if server["trust"] != "workspace":
            raise SkillBundleError(400, "skill_bundle.mcp_untrusted", "MCP server must be Workspace-approved")

    adaptations = manifest["provider_adaptations"]
    if not isinstance(adaptations, dict) or not adaptations or set(adaptations) - {"qoder", "codex"}:
        raise SkillBundleError(400, "skill_bundle.adaptation_invalid", "Provider adaptations are invalid")
    if "qoder" in adaptations and adaptations["qoder"] != _QODER_ADAPTATION:
        raise SkillBundleError(400, "skill_bundle.adaptation_invalid", "Qoder adaptation is unsupported")
    if "codex" in adaptations and adaptations["codex"] != _CODEX_ADAPTATION:
        raise SkillBundleError(400, "skill_bundle.adaptation_invalid", "Codex adaptation is unsupported")

    compatibility = manifest["compatibility"]
    if not isinstance(compatibility, dict) or set(compatibility) != {"providers", "required_capabilities", "forbidden_capabilities"}:
        raise SkillBundleError(400, "skill_bundle.compatibility_invalid", "Compatibility fields are invalid")
    providers = compatibility["providers"]
    if not isinstance(providers, list) or not providers or any(not isinstance(provider, str) for provider in providers) or len(set(providers)) != len(providers) or set(providers) - {"qoder", "codex"}:
        raise SkillBundleError(400, "skill_bundle.compatibility_invalid", "Compatible Providers are invalid")
    if any(provider not in adaptations for provider in providers):
        raise SkillBundleError(400, "skill_bundle.adaptation_missing", "Every compatible Provider needs an adaptation")
    required = compatibility["required_capabilities"]
    forbidden = compatibility["forbidden_capabilities"]
    if not isinstance(required, list) or not required or any(not isinstance(capability, str) for capability in required) or len(set(required)) != len(required) or set(required) - {"structured_output", "repository_read"}:
        raise SkillBundleError(400, "skill_bundle.compatibility_invalid", "Required capabilities are invalid")
    if not isinstance(forbidden, list) or any(not isinstance(capability, str) for capability in forbidden) or len(set(forbidden)) != len(forbidden) or set(forbidden) - {"write", "command_network"}:
        raise SkillBundleError(400, "skill_bundle.compatibility_invalid", "Forbidden capabilities are invalid")
    return copy.deepcopy(manifest)


def verify_local_source(root: Path, source: Path, manifest: dict[str, Any], *, exclude_git_metadata: bool = False) -> dict[str, str]:
    root = root.resolve()
    source = source.resolve()
    if not source.is_relative_to(root) or not source.is_dir():
        raise SkillBundleError(400, "skill_bundle.source_outside_root", "Source must be a directory inside the configured root")
    source_files = []
    for current, dirs, files in os.walk(source, followlinks=False):
        current_path = Path(current)
        dirs.sort()
        files.sort()
        if exclude_git_metadata and current_path == source:
            dirs[:] = [name for name in dirs if name != ".git"]
        for name in [*dirs, *files]:
            if (current_path / name).is_symlink():
                raise SkillBundleError(400, "skill_bundle.symlink_forbidden", "Skill Bundle sources cannot contain symlinks")
        source_files.extend(current_path / name for name in files if (current_path / name).is_file())
    for skill in manifest["skills"]:
        if exclude_git_metadata and Path(skill["entry"]).parts[0] == ".git":
            raise SkillBundleError(400, "skill_bundle.entry_invalid", "Skill entry cannot be inside Git metadata")
        entry = (source / skill["entry"]).resolve()
        if not entry.is_relative_to(source) or not entry.is_file() or entry.is_symlink():
            raise SkillBundleError(400, "skill_bundle.entry_missing", f"Skill entry {skill['entry']} is missing or unsafe")
    digest = hashlib.sha256()
    for path in sorted(source_files, key=lambda item: item.relative_to(source).as_posix()):
        relative = path.relative_to(source).as_posix()
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return {"source_uri": str(source), "source_checksum": "sha256:" + digest.hexdigest()}


def _bundle_etag(row) -> str:
    payload = {
        "id": str(row["id"]), "workspace_id": str(row["workspace_id"]), "key": row["key"],
        "name": row["name"], "description": row["description"], "source_type": row["source_type"],
        "source_uri": row["source_uri"], "enabled": row["enabled"],
        "deleted_at": row["deleted_at"].isoformat() if row["deleted_at"] else None,
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else None,
    }
    return f'"{hashlib.sha256(_canonical_json(payload).encode()).hexdigest()[:32]}"'


def _version_etag(row) -> str:
    payload = {
        "id": str(row["id"]), "bundle_id": str(row["bundle_id"]), "version": row["version"],
        "status": row["status"], "source_type": row["source_type"], "source_uri": row["source_uri"],
        "source_ref": row["source_ref"], "manifest": row["manifest"],
        "checksum": row["checksum"], "created_at": row["created_at"].isoformat() if row["created_at"] else None,
        "published_at": row["published_at"].isoformat() if row["published_at"] else None,
        "archived_at": row["archived_at"].isoformat() if row["archived_at"] else None,
    }
    return f'"{hashlib.sha256(_canonical_json(payload).encode()).hexdigest()[:32]}"'


class SkillBundleService:
    def __init__(self, engine: Engine, source_root: Path, *, git_installer: GitSourceInstaller | None = None) -> None:
        self.engine = engine
        self.source_root = source_root
        self.git_installer = git_installer or GitSourceInstaller(source_root)

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _workspace(self, connection, workspace_id: str) -> None:
        if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
            raise SkillBundleError(404, "skill_bundle.workspace_not_found", "Workspace not found")

    def _audit(self, connection, action: str, bundle_id: str, workspace_id: str, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type="service", auth_method="api_key",
            request_id=(metadata or {}).get("request_id") or str(uuid4()), action=action,
            target_type="skill_bundle", target_id=bundle_id,
            metadata={"workspace_id": workspace_id, **(metadata or {})}, security_class="standard",
        ))

    def _bundle_metadata(self, row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "workspace_id": str(row["workspace_id"]), "key": row["key"],
            "name": row["name"], "description": row["description"], "source_type": row["source_type"],
            "source_uri": row["source_uri"], "enabled": row["enabled"], "etag": _bundle_etag(row),
            "created_at": row["created_at"].isoformat(), "updated_at": row["updated_at"].isoformat(),
            "deleted_at": row["deleted_at"].isoformat() if row["deleted_at"] else None,
        }

    def _version_metadata(self, row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "bundle_id": str(row["bundle_id"]), "version": row["version"],
            "status": row["status"], "source_type": row["source_type"], "source_uri": row["source_uri"],
        "source_ref": row["source_ref"], "manifest": row["manifest"],
            "checksum": row["checksum"], "etag": _version_etag(row),
            "created_at": row["created_at"].isoformat(),
            "published_at": row["published_at"].isoformat() if row["published_at"] else None,
            "archived_at": row["archived_at"].isoformat() if row["archived_at"] else None,
        }

    def _verify(self, manifest: dict[str, Any], source_uri: str) -> dict[str, str]:
        return verify_local_source(self.source_root, Path(source_uri), manifest)

    def _install_git_source(self, source_uri: str, source_ref: str | None, manifest: dict[str, Any]) -> tuple[Path, str, dict[str, str]]:
        if source_ref is None:
            raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source_ref is required")
        source_uri, source_ref = validate_git_source(source_uri, source_ref)
        verification: dict[str, str] = {}

        def validate(source: Path) -> None:
            verification.update(verify_local_source(self.source_root, source, manifest, exclude_git_metadata=True))

        installed = self.git_installer.install(source_uri, source_ref, validator=validate)
        return installed, source_ref, verification

    @staticmethod
    def _git_version_ref(commit: str, tree_checksum: str) -> str:
        return f"git:{commit}:{tree_checksum}"

    @staticmethod
    def _tree_checksum(source_ref: str) -> str:
        if ":sha256:" not in source_ref:
            raise SkillBundleError(409, "skill_bundle.source_changed", "Skill Bundle Git source reference is invalid")
        return "sha256:" + source_ref.rsplit(":sha256:", 1)[1]

    def create(self, workspace_id: str, key: str, name: str, description: str, source_uri: str, manifest: dict[str, Any], request_id: str | None = None, *, source_type: str = "local", source_ref: str | None = None) -> dict[str, Any]:
        if not name or not description:
            raise SkillBundleError(400, "skill_bundle.name_invalid", "name and description are required")
        validated = validate_manifest(manifest, expected_key=key, expected_version=1, expected_status="draft")
        installed_path = None
        commit = None
        installed_source = None
        if source_type == "git":
            installed_path, commit, installed_source = self._install_git_source(source_uri, source_ref, validated)
        elif source_type != "local":
            raise SkillBundleError(400, "skill_bundle.git_source_invalid", "source_type must be local or git")
        bundle_id = uuid4()
        version_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                if installed_path:
                    source = installed_source
                    persisted_uri = str(installed_path)
                    version_ref = self._git_version_ref(commit, source["source_checksum"])
                else:
                    source = self._verify(validated, source_uri)
                    persisted_uri = source["source_uri"]
                    version_ref = source["source_checksum"]
                connection.execute(insert(domain.skill_bundles).values(
                    id=bundle_id, workspace_id=workspace_id, key=key, name=name,
                    description=description, source_type=source_type, source_uri=persisted_uri,
                    enabled=True, created_at=now, updated_at=now,
                ))
                connection.execute(insert(domain.skill_bundle_versions).values(
                    id=version_id, bundle_id=bundle_id, version=1, status="draft",
                    source_ref=version_ref, source_type=source_type, source_uri=persisted_uri,
                    manifest=validated,
                    checksum=canonical_checksum(validated), created_at=now,
                ))
                self._audit(connection, "skill_bundle.created", str(bundle_id), workspace_id, {"request_id": request_id, "version": 1, "source_checksum": version_ref})
        except SkillBundleError:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise
        except IntegrityError as exc:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise SkillBundleError(409, "skill_bundle.key_conflict", "Skill Bundle key already exists") from exc
        except SQLAlchemyError as exc:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        except Exception:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise
        return self.get(bundle_id, workspace_id)

    def list(self, workspace_id: str) -> list[dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                rows = connection.execute(select(domain.skill_bundles).where(
                    domain.skill_bundles.c.workspace_id == workspace_id,
                    domain.skill_bundles.c.deleted_at.is_(None),
                ).order_by(domain.skill_bundles.c.key)).mappings().all()
            return [self._bundle_metadata(row) for row in rows]
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc

    def _bundle(self, connection, bundle_id: str, workspace_id: str, *, lock: bool = False):
        statement = select(domain.skill_bundles).where(
            domain.skill_bundles.c.id == bundle_id,
            domain.skill_bundles.c.workspace_id == workspace_id,
            domain.skill_bundles.c.deleted_at.is_(None),
        )
        if lock:
            statement = statement.with_for_update()
        return connection.execute(statement).mappings().first()

    def _version(self, connection, version_id: str, workspace_id: str, *, lock: bool = False):
        statement = select(domain.skill_bundle_versions).join(domain.skill_bundles).where(
            domain.skill_bundle_versions.c.id == version_id,
            domain.skill_bundles.c.workspace_id == workspace_id,
        )
        if lock:
            statement = statement.with_for_update(of=domain.skill_bundle_versions)
        return connection.execute(statement).mappings().first()

    def get(self, bundle_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._bundle(connection, bundle_id, workspace_id)
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        if row is None:
            raise SkillBundleError(404, "skill_bundle.not_found", "Skill Bundle not found")
        return self._bundle_metadata(row)

    def get_version(self, version_id: str, workspace_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id)
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        if row is None:
            raise SkillBundleError(404, "skill_bundle.version_not_found", "Skill Bundle version not found")
        return self._version_metadata(row)

    def list_versions(self, bundle_id: str, workspace_id: str) -> list[dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                if self._bundle(connection, bundle_id, workspace_id) is None:
                    raise SkillBundleError(404, "skill_bundle.not_found", "Skill Bundle not found")
                rows = connection.execute(select(domain.skill_bundle_versions).where(
                    domain.skill_bundle_versions.c.bundle_id == bundle_id,
                ).order_by(domain.skill_bundle_versions.c.version.desc())).mappings().all()
            return [self._version_metadata(row) for row in rows]
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc

    def create_draft(self, bundle_id: str, workspace_id: str, source_uri: str, manifest: dict[str, Any], if_match: str | None, request_id: str | None = None, *, source_type: str = "local", source_ref: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        installed_path = None
        installed_source = None
        commit = None
        expected_version = None
        if source_type == "git":
            try:
                with self.engine.connect() as connection:
                    self._workspace(connection, workspace_id)
                    bundle = self._bundle(connection, bundle_id, workspace_id)
                    if bundle is None:
                        raise SkillBundleError(404, "skill_bundle.not_found", "Skill Bundle not found")
                    if _bundle_etag(bundle) != if_match:
                        raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current Bundle")
                    expected_version = (connection.execute(select(func.max(domain.skill_bundle_versions.c.version)).where(
                        domain.skill_bundle_versions.c.bundle_id == bundle_id,
                    )).scalar() or 0) + 1
                    validated = validate_manifest(manifest, expected_key=bundle["key"], expected_version=expected_version, expected_status="draft")
            except SkillBundleError:
                raise
            except SQLAlchemyError as exc:
                raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
            installed_path, commit, installed_source = self._install_git_source(source_uri, source_ref, validated)
        elif source_type != "local":
            raise SkillBundleError(400, "skill_bundle.git_source_invalid", "source_type must be local or git")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                bundle = self._bundle(connection, bundle_id, workspace_id, lock=True)
                if bundle is None:
                    raise SkillBundleError(404, "skill_bundle.not_found", "Skill Bundle not found")
                if _bundle_etag(bundle) != if_match:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current Bundle")
                version = connection.execute(select(func.max(domain.skill_bundle_versions.c.version)).where(
                    domain.skill_bundle_versions.c.bundle_id == bundle_id,
                )).scalar() or 0
                version += 1
                if expected_version is not None and version != expected_version:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "Concurrent draft creation conflicted")
                validated = validate_manifest(manifest, expected_key=bundle["key"], expected_version=version, expected_status="draft")
                if installed_path:
                    source = installed_source
                    persisted_uri = str(installed_path)
                    version_ref = self._git_version_ref(commit, source["source_checksum"])
                else:
                    source = self._verify(validated, source_uri)
                    persisted_uri = source["source_uri"]
                    version_ref = source["source_checksum"]
                connection.execute(insert(domain.skill_bundle_versions).values(
                    id=uuid4(), bundle_id=bundle_id, version=version, status="draft",
                    source_ref=version_ref, source_type=source_type, source_uri=persisted_uri,
                    manifest=validated,
                    checksum=canonical_checksum(validated), created_at=now,
                ))
                connection.execute(update(domain.skill_bundles).where(domain.skill_bundles.c.id == bundle_id).values(
                    source_type=source_type, source_uri=persisted_uri, updated_at=now,
                ))
                self._audit(connection, "skill_bundle.draft_created", bundle_id, workspace_id, {"request_id": request_id, "version": version, "source_checksum": version_ref})
        except SkillBundleError:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise
        except IntegrityError as exc:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise SkillBundleError(409, "skill_bundle.version_conflict", "Concurrent draft creation conflicted") from exc
        except SQLAlchemyError as exc:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        except Exception:
            if installed_path:
                shutil.rmtree(installed_path, ignore_errors=True)
            raise
        return self.list_versions(bundle_id, workspace_id)[0]

    def update_draft(self, version_id: str, workspace_id: str, manifest: dict[str, Any], if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise SkillBundleError(404, "skill_bundle.version_not_found", "Skill Bundle version not found")
                if _version_etag(row) != if_match:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current version")
                if row["status"] != "draft":
                    raise SkillBundleError(409, "skill_bundle.version_immutable", "Only draft versions can be edited")
                validated = validate_manifest(manifest, expected_key=row["manifest"]["key"], expected_version=row["version"], expected_status="draft")
                connection.execute(update(domain.skill_bundle_versions).where(domain.skill_bundle_versions.c.id == version_id).values(
                    manifest=validated, checksum=canonical_checksum(validated),
                ))
                self._audit(connection, "skill_bundle.draft_updated", str(row["bundle_id"]), workspace_id, {"request_id": request_id, "version": row["version"]})
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def publish(self, version_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise SkillBundleError(404, "skill_bundle.version_not_found", "Skill Bundle version not found")
                if _version_etag(row) != if_match:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current version")
                if row["status"] != "draft":
                    raise SkillBundleError(409, "skill_bundle.version_immutable", "Only draft versions can be published")
                source = verify_local_source(self.source_root, Path(row["source_uri"]), row["manifest"], exclude_git_metadata=True) if row["source_type"] == "git" else self._verify(row["manifest"], row["source_uri"])
                expected_source_ref = self._tree_checksum(row["source_ref"]) if row["source_type"] == "git" else row["source_ref"]
                if source["source_checksum"] != expected_source_ref:
                    raise SkillBundleError(409, "skill_bundle.source_changed", "Skill Bundle source changed after draft verification")
                published_manifest = {**row["manifest"], "status": "published"}
                connection.execute(update(domain.skill_bundle_versions).where(
                    domain.skill_bundle_versions.c.bundle_id == row["bundle_id"],
                    domain.skill_bundle_versions.c.status == "published",
                ).values(
                    status="archived", archived_at=now,
                    manifest=text("jsonb_set(manifest, '{status}'::text[], '\"archived\"'::jsonb)"),
                ))
                connection.execute(update(domain.skill_bundle_versions).where(domain.skill_bundle_versions.c.id == version_id).values(
                    status="published", manifest=published_manifest, published_at=now,
                ))
                self._audit(connection, "skill_bundle.published", str(row["bundle_id"]), workspace_id, {"request_id": request_id, "version": row["version"], "checksum": row["checksum"], "source_checksum": row["source_ref"]})
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def archive(self, version_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> dict[str, Any]:
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id, lock=True)
                if row is None:
                    raise SkillBundleError(404, "skill_bundle.version_not_found", "Skill Bundle version not found")
                if _version_etag(row) != if_match:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current version")
                if row["status"] != "published":
                    raise SkillBundleError(409, "skill_bundle.version_immutable", "Only published versions can be archived")
                connection.execute(update(domain.skill_bundle_versions).where(domain.skill_bundle_versions.c.id == version_id).values(
                    status="archived", manifest={**row["manifest"], "status": "archived"}, archived_at=now,
                ))
                self._audit(connection, "skill_bundle.archived", str(row["bundle_id"]), workspace_id, {"request_id": request_id, "version": row["version"]})
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        return self.get_version(version_id, workspace_id)

    def delete(self, bundle_id: str, workspace_id: str, if_match: str | None, request_id: str | None = None) -> None:
        if not if_match:
            raise SkillBundleError(428, "skill_bundle.precondition_required", "If-Match is required")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._workspace(connection, workspace_id)
                row = self._bundle(connection, bundle_id, workspace_id, lock=True)
                if row is None:
                    raise SkillBundleError(404, "skill_bundle.not_found", "Skill Bundle not found")
                if _bundle_etag(row) != if_match:
                    raise SkillBundleError(409, "skill_bundle.version_conflict", "If-Match does not match current Bundle")
                connection.execute(update(domain.skill_bundles).where(domain.skill_bundles.c.id == bundle_id).values(
                    deleted_at=now, enabled=False, updated_at=now,
                ))
                self._audit(connection, "skill_bundle.deleted", bundle_id, workspace_id, {"request_id": request_id})
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc

    def snapshot(self, version_id: str, workspace_id: str, provider_code: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self._workspace(connection, workspace_id)
                row = self._version(connection, version_id, workspace_id)
        except SkillBundleError:
            raise
        except SQLAlchemyError as exc:
            raise SkillBundleError(503, "skill_bundle.storage_unavailable", "Skill Bundle storage is unavailable") from exc
        if row is None or row["status"] != "published":
            raise SkillBundleError(404, "skill_bundle.published_version_not_found", "Published Skill Bundle version not found")
        adaptation = row["manifest"]["provider_adaptations"].get(provider_code)
        if adaptation is None or provider_code not in row["manifest"]["compatibility"]["providers"]:
            raise SkillBundleError(400, "skill_bundle.provider_unsupported", "Provider is not supported by this Skill Bundle")
        return {
            "skill_version_id": str(row["id"]),
            "key": row["manifest"]["key"],
            "version": row["version"],
            "checksum": row["checksum"],
            "source_ref": row["source_ref"],
            "source_uri": row["source_uri"],
            "manifest": row["manifest"],
            "selected_provider_adaptation": adaptation,
        }

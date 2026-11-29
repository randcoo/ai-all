from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.provider_credentials.crypto import EnvelopeCrypto, EncryptedEnvelope
from app.modules.provider_credentials.errors import CredentialError
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.metadata import mask_secret


@dataclass(frozen=True)
class ResolvedCredential:
    credential_id: str
    credential_version: int
    credential_owner_user_id: str
    provider_code: str
    secret: str
    kek_version: str


class UnavailableCredentialValidator:
    def validate(self, provider_code: str, secret: str) -> None:
        raise CredentialError(503, "credential.validation_unavailable", "No real Provider validator is configured")


class CredentialService:
    def __init__(self, engine: Engine, kek: LocalKekProvider, validator) -> None:
        self.engine = engine
        self.kek = kek
        self.validator = validator

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _provider(self, connection, provider_code: str) -> None:
        row = connection.execute(select(domain.provider_catalog).where(
            domain.provider_catalog.c.code == provider_code,
            domain.provider_catalog.c.enabled.is_(True),
        )).first()
        if row is None:
            raise CredentialError(404, "credential.provider_not_found", "Provider is unknown or disabled")

    def _user(self, connection, user_id: str) -> None:
        if connection.execute(select(domain.users.c.id).where(domain.users.c.id == user_id)).first() is None:
            raise CredentialError(404, "credential.user_not_found", "User not found")

    def _validate_secret(self, provider_code: str, secret: str) -> None:
        if not isinstance(secret, str) or not secret or len(secret) > 16384 or "\x00" in secret:
            raise CredentialError(400, "credential.secret_invalid", "Secret must be a non-empty bounded string without NUL bytes")
        try:
            self.validator.validate(provider_code, secret)
        except CredentialError:
            raise
        except Exception as exc:
            raise CredentialError(502, "credential.validation_failed", "Provider validation failed") from exc

    def _ensure_registry(self, connection) -> None:
        connection.execute(pg_insert(domain.credential_key_registry).values(
            kek_ref=self.kek.ref,
            kek_version=self.kek.version,
            status="active",
        ).on_conflict_do_nothing(index_elements=[domain.credential_key_registry.c.kek_ref, domain.credential_key_registry.c.kek_version]))

    def _metadata(self, row) -> dict[str, Any]:
        metadata = row["metadata"] or {}
        return {
            "id": str(row["id"]),
            "user_id": str(row["user_id"]),
            "provider": row["provider_code"],
            "version": row["version"],
            "status": row["status"],
            "masked_hint": metadata.get("masked_hint"),
            "key_version": row["kek_version"],
            "expires_at": row["expires_at"].isoformat() if row["expires_at"] else None,
            "created_at": row["created_at"].isoformat(),
            "updated_at": row["updated_at"].isoformat(),
            "last_used_at": row["last_used_at"].isoformat() if row["last_used_at"] else None,
            "rotated_at": row["rotated_at"].isoformat() if row["rotated_at"] else None,
            "revoked_at": row["revoked_at"].isoformat() if row["revoked_at"] else None,
        }

    def _audit(self, connection, action: str, credential_id: str, user_id: str, provider_code: str, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), actor_type="service", auth_method="api_key", request_id=(metadata or {}).get("request_id") or str(uuid4()),
            action=action, target_type="provider_credential", target_id=credential_id,
            metadata={"user_id": user_id, "provider": provider_code, **(metadata or {})},
            security_class="security",
        ))

    def _create_or_rotate(self, user_id: str, provider_code: str, secret: str, expires_at: datetime | None, request_id: str | None, rotate: bool) -> dict[str, Any]:
        self._validate_secret(provider_code, secret)
        if expires_at is not None and expires_at.tzinfo is None:
            raise CredentialError(400, "credential.expiry_invalid", "expires_at must include a timezone")
        credential_id = uuid4()
        binding = {
            "credential_id": str(credential_id), "user_id": user_id, "provider_code": provider_code,
            "kek_ref": self.kek.ref, "kek_version": self.kek.version, "kek_material_id": self.kek.material_id,
        }
        try:
            envelope = EnvelopeCrypto(self.kek.key).encrypt(secret, binding)
        except KekUnavailableError as exc:
            raise CredentialError(503, "credential.kek_unavailable", "KEK is unavailable") from exc
        now = self._now()
        try:
            with self.engine.begin() as connection:
                self._provider(connection, provider_code)
                self._user(connection, user_id)
                self._ensure_registry(connection)
                existing = connection.execute(select(domain.provider_credentials).where(
                    domain.provider_credentials.c.user_id == user_id,
                    domain.provider_credentials.c.provider_code == provider_code,
                ).order_by(domain.provider_credentials.c.version).with_for_update()).mappings().all()
                active = [row for row in existing if row["status"] == "active"]
                if rotate and not active:
                    raise CredentialError(404, "credential.not_found", "No active credential to rotate")
                version = max((row["version"] for row in existing), default=0) + 1
                for row in active:
                    connection.execute(update(domain.provider_credentials).where(domain.provider_credentials.c.id == row["id"]).values(
                        status="decrypt_only", rotated_at=now, updated_at=now,
                    ))
                connection.execute(insert(domain.provider_credentials).values(
                    id=credential_id, user_id=user_id, provider_code=provider_code, version=version,
                    ciphertext=envelope.ciphertext, nonce=envelope.nonce, wrapped_dek=envelope.wrapped_dek,
                    kek_ref=self.kek.ref, kek_version=self.kek.version, kek_material_id=self.kek.material_id,
                    aead=envelope.aead, format_version=envelope.format_version, dek_id=envelope.dek_id,
                    metadata={"masked_hint": mask_secret(secret), "auth_mode": "pat" if provider_code == "qoder" else "api_key"},
                    status="active", expires_at=expires_at, created_at=now, updated_at=now,
                ))
                self._audit(
                    connection, "credential.rotated" if rotate else "credential.created",
                    str(credential_id), user_id, provider_code,
                    {"request_id": request_id, "version": version, "validated": True},
                )
        except CredentialError:
            raise
        except IntegrityError as exc:
            raise CredentialError(409, "credential.version_conflict", "Concurrent credential activation conflicted") from exc
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc
        return self.get(credential_id, user_id)

    def create(self, user_id: str, provider_code: str, secret: str, expires_at: datetime | None = None, request_id: str | None = None) -> dict[str, Any]:
        return self._create_or_rotate(user_id, provider_code, secret, expires_at, request_id, False)

    def rotate(self, user_id: str, provider_code: str, secret: str, expires_at: datetime | None = None, request_id: str | None = None) -> dict[str, Any]:
        return self._create_or_rotate(user_id, provider_code, secret, expires_at, request_id, True)

    def list(self, user_id: str, provider_code: str | None = None) -> list[dict[str, Any]]:
        statement = select(domain.provider_credentials).where(domain.provider_credentials.c.user_id == user_id)
        if provider_code:
            statement = statement.where(domain.provider_credentials.c.provider_code == provider_code)
        statement = statement.order_by(domain.provider_credentials.c.provider_code, domain.provider_credentials.c.version.desc())
        try:
            with self.engine.connect() as connection:
                rows = connection.execute(statement).mappings().all()
            return [self._metadata(row) for row in rows]
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc

    def get(self, credential_id: str, user_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                row = connection.execute(select(domain.provider_credentials).where(
                    domain.provider_credentials.c.id == credential_id,
                    domain.provider_credentials.c.user_id == user_id,
                )).mappings().first()
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc
        if row is None:
            raise CredentialError(404, "credential.not_found", "Credential not found")
        return self._metadata(row)

    def revoke(self, credential_id: str, user_id: str, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                row = connection.execute(select(domain.provider_credentials).where(
                    domain.provider_credentials.c.id == credential_id,
                    domain.provider_credentials.c.user_id == user_id,
                ).with_for_update()).mappings().first()
                if row is None:
                    raise CredentialError(404, "credential.not_found", "Credential not found")
                if row["status"] not in {"active", "decrypt_only"}:
                    raise CredentialError(409, "credential.status_conflict", "Credential cannot be revoked from its current status")
                connection.execute(update(domain.provider_credentials).where(domain.provider_credentials.c.id == credential_id).values(
                    status="revoked", revoked_at=now, updated_at=now,
                ))
                self._audit(connection, "credential.revoked", credential_id, user_id, row["provider_code"], {"request_id": request_id, "version": row["version"]})
        except CredentialError:
            raise
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc
        return self.get(credential_id, user_id)

    def _record_failure(self, action: str, snapshot: dict, detail_code: str) -> None:
        try:
            with self.engine.begin() as connection:
                self._audit(
                    connection, action, str(snapshot.get("credential_id", "unknown")),
                    str(snapshot.get("credential_owner_user_id", "unknown")),
                    str(snapshot.get("provider_code", "unknown")),
                    {"code": detail_code},
                )
        except SQLAlchemyError:
            pass

    def resolve(self, snapshot: dict[str, Any], *, require_active: bool = False) -> ResolvedCredential:
        required = ("credential_id", "credential_version", "credential_owner_user_id", "provider_code", "credential_kek_version")
        if any(key not in snapshot for key in required):
            raise CredentialError(400, "credential.snapshot_invalid", "Credential snapshot is incomplete")
        try:
            with self.engine.connect() as connection:
                row = connection.execute(select(domain.provider_credentials).where(
                    domain.provider_credentials.c.id == snapshot["credential_id"],
                    domain.provider_credentials.c.user_id == snapshot["credential_owner_user_id"],
                    domain.provider_credentials.c.provider_code == snapshot["provider_code"],
                    domain.provider_credentials.c.version == snapshot["credential_version"],
                    domain.provider_credentials.c.kek_version == snapshot["credential_kek_version"],
                )).mappings().first()
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc
        if row is None:
            raise CredentialError(404, "credential.not_found", "Exact credential snapshot was not found")
        if row["status"] == "revoked":
            self._record_failure("credential.resolve_rejected", snapshot, "revoked")
            raise CredentialError(403, "credential.revoked", "Credential is revoked")
        allowed_statuses = {"active"} if require_active else {"active", "decrypt_only"}
        if row["status"] not in allowed_statuses:
            self._record_failure("credential.resolve_rejected", snapshot, row["status"])
            raise CredentialError(403, "credential.status_not_usable", "Credential status does not permit resolution")
        if row["expires_at"] and row["expires_at"] <= self._now():
            self._record_failure("credential.expired", snapshot, "expired")
            raise CredentialError(403, "credential.expired", "Credential is expired")
        binding = {
            "credential_id": str(row["id"]), "user_id": str(row["user_id"]), "provider_code": row["provider_code"],
            "kek_ref": row["kek_ref"], "kek_version": row["kek_version"], "kek_material_id": row["kek_material_id"],
        }
        envelope = EncryptedEnvelope(row["ciphertext"], row["nonce"], row["wrapped_dek"], str(row["dek_id"]), row["aead"], row["format_version"])
        try:
            secret = EnvelopeCrypto(self.kek.key).decrypt(envelope, binding)
        except (InvalidTag, UnicodeDecodeError, ValueError):
            self._record_failure("credential.decryption_failed", snapshot, "authentication_failed")
            raise CredentialError(409, "credential.decryption_failed", "Credential decryption failed")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                connection.execute(update(domain.provider_credentials).where(domain.provider_credentials.c.id == row["id"]).values(last_used_at=now, updated_at=now))
                self._audit(connection, "credential.resolved", str(row["id"]), str(row["user_id"]), row["provider_code"], {"version": row["version"]})
        except SQLAlchemyError as exc:
            raise CredentialError(503, "credential.storage_unavailable", "Credential storage is unavailable") from exc
        return ResolvedCredential(str(row["id"]), row["version"], str(row["user_id"]), row["provider_code"], secret, row["kek_version"])

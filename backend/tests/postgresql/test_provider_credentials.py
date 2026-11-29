from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, select, text

from app.db import schema as domain
from app.modules.provider_credentials.errors import CredentialError
from app.modules.provider_credentials.isolation import temporary_provider_home
from app.modules.provider_credentials.kek import LocalKekProvider
from app.modules.provider_credentials.service import CredentialService, UnavailableCredentialValidator


class AcceptingValidator:
    def validate(self, provider_code: str, secret: str) -> None:
        if secret == "rejected":
            raise CredentialError(400, "credential.validation_failed", "Provider rejected the Secret")


def _user(engine) -> str:
    user_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.users).values(
            id=user_id, email=f"credential-{user_id}@example.com", display_name="Credential Test",
        ))
    return user_id


def _service(engine, validator=None) -> CredentialService:
    return CredentialService(
        engine,
        LocalKekProvider(key=bytes(range(32)), ref="local", version="1"),
        validator or AcceptingValidator(),
    )


def test_create_rotate_resolve_exact_version_and_metadata(migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = _user(engine)
    service = _service(engine)

    first = service.create(user_id, "qoder", "sk-first-secret")
    assert first["version"] == 1
    assert first["status"] == "active"
    assert first["masked_hint"] == "sk-...cret"
    assert not {"secret", "ciphertext", "nonce", "wrapped_dek", "dek_id"} & first.keys()

    second = service.rotate(user_id, "qoder", "sk-second-secret")
    assert second["version"] == 2
    assert second["status"] == "active"
    old = service.get(first["id"], user_id)
    assert old["status"] == "decrypt_only"

    resolved_old = service.resolve({
        "credential_id": first["id"], "credential_version": 1, "credential_owner_user_id": user_id,
        "provider_code": "qoder", "credential_kek_version": "1",
    })
    assert resolved_old.secret == "sk-first-secret"
    with pytest.raises(CredentialError) as rotated:
        service.resolve({
            "credential_id": first["id"], "credential_version": 1, "credential_owner_user_id": user_id,
            "provider_code": "qoder", "credential_kek_version": "1",
        }, require_active=True)
    assert rotated.value.code == "credential.status_not_usable"
    resolved_new = service.resolve({
        "credential_id": second["id"], "credential_version": 2, "credential_owner_user_id": user_id,
        "provider_code": "qoder", "credential_kek_version": "1",
    })
    assert resolved_new.secret == "sk-second-secret"

    with engine.connect() as connection:
        row = connection.execute(select(domain.provider_credentials).where(domain.provider_credentials.c.id == first["id"])).mappings().one()
    assert b"sk-first-secret" not in row["ciphertext"]
    assert b"sk-first-secret" not in row["wrapped_dek"]
    engine.dispose()


def test_validation_failure_creates_no_credential(migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = _user(engine)
    service = _service(engine)
    with pytest.raises(CredentialError) as caught:
        service.create(user_id, "qoder", "rejected")
    assert caught.value.code == "credential.validation_failed"
    assert service.list(user_id) == []
    engine.dispose()


def test_revoke_expiry_and_no_fallback(migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = _user(engine)
    other_user = _user(engine)
    service = _service(engine)
    credential = service.create(user_id, "qoder", "sk-active-secret")

    service.revoke(credential["id"], user_id)
    snapshot = {
        "credential_id": credential["id"], "credential_version": 1, "credential_owner_user_id": user_id,
        "provider_code": "qoder", "credential_kek_version": "1",
    }
    with pytest.raises(CredentialError) as revoked:
        service.resolve(snapshot)
    assert revoked.value.code == "credential.revoked"
    with pytest.raises(CredentialError) as wrong_owner:
        service.resolve({**snapshot, "credential_owner_user_id": other_user})
    assert wrong_owner.value.status == 404

    expired = service.create(user_id, "codex", "sk-expired-secret", expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
    with pytest.raises(CredentialError) as expired_error:
        service.resolve({
            "credential_id": expired["id"], "credential_version": 1, "credential_owner_user_id": user_id,
            "provider_code": "codex", "credential_kek_version": "1",
        })
    assert expired_error.value.code == "credential.expired"
    engine.dispose()


def test_tampered_ciphertext_fails_closed(migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = _user(engine)
    service = _service(engine)
    credential = service.create(user_id, "qoder", "sk-tamper-secret")
    with engine.begin() as connection:
        row = connection.execute(select(domain.provider_credentials).where(domain.provider_credentials.c.id == credential["id"])).mappings().one()
        tampered = bytes([row["ciphertext"][0] ^ 1]) + row["ciphertext"][1:]
        connection.execute(text(
            "UPDATE integrations.provider_credentials SET ciphertext = :ciphertext WHERE id = :id"
        ), {"ciphertext": tampered, "id": credential["id"]})
    with pytest.raises(CredentialError) as caught:
        service.resolve({
            "credential_id": credential["id"], "credential_version": 1, "credential_owner_user_id": user_id,
            "provider_code": "qoder", "credential_kek_version": "1",
        })
    assert caught.value.code == "credential.decryption_failed"
    engine.dispose()


def test_unavailable_validator_refuses_activation(migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = _user(engine)
    service = _service(engine, UnavailableCredentialValidator())
    with pytest.raises(CredentialError) as caught:
        service.create(user_id, "qoder", "sk-unchecked")
    assert caught.value.status == 503
    assert caught.value.code == "credential.validation_unavailable"
    assert service.list(user_id) == []
    engine.dispose()


def test_temporary_provider_home_is_private_and_cleaned(tmp_path: Path) -> None:
    from app.modules.provider_credentials.service import ResolvedCredential

    resolved = ResolvedCredential(
        credential_id=str(uuid4()), credential_version=1, credential_owner_user_id=str(uuid4()),
        provider_code="qoder", secret="sk-home-secret", kek_version="1",
    )
    task_root = tmp_path / "task"
    with temporary_provider_home(resolved, task_root) as (home, env):
        assert home.exists()
        assert home.stat().st_mode & 0o777 == 0o700
        assert env["QODER_PERSONAL_ACCESS_TOKEN"] == "sk-home-secret"
        assert env["QODER_CONFIG_DIR"] == str(home)
        assert "GITHUB_TOKEN" not in env
        saved_path = home
    assert not saved_path.exists()

    codex = ResolvedCredential(
        credential_id=str(uuid4()), credential_version=1, credential_owner_user_id=str(uuid4()),
        provider_code="codex", secret="sk-codex-secret", kek_version="1",
    )
    with pytest.raises(RuntimeError):
        with temporary_provider_home(codex, task_root) as (_, env):
            assert env["CODEX_API_KEY"] == "sk-codex-secret"
            assert Path(env["CODEX_HOME"]).is_absolute()
            raise RuntimeError("simulated failure")
    assert not any(task_root.iterdir())

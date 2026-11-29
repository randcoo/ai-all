import pytest

from app.modules.provider_credentials.crypto import EnvelopeCrypto
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.metadata import mask_secret, redact_mapping


BINDING = {
    "credential_id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d50",
    "user_id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d51",
    "provider_code": "qoder",
    "kek_ref": "local",
    "kek_version": "1",
    "kek_material_id": "a" * 32,
}


def test_envelope_round_trip_and_unique_nonces() -> None:
    crypto = EnvelopeCrypto(bytes(range(32)))
    first = crypto.encrypt("sk-test-secret", BINDING)
    second = crypto.encrypt("sk-test-secret", BINDING)

    assert crypto.decrypt(first, BINDING) == "sk-test-secret"
    assert first.nonce != second.nonce
    assert first.wrapped_dek != second.wrapped_dek
    assert len(first.nonce) == 12
    assert len(first.wrapped_dek) == 60
    assert b"sk-test-secret" not in first.ciphertext
    assert b"sk-test-secret" not in first.wrapped_dek


def test_tamper_and_wrong_key_fail_closed() -> None:
    crypto = EnvelopeCrypto(bytes(range(32)))
    envelope = crypto.encrypt("sk-test-secret", BINDING)

    with pytest.raises(Exception):
        crypto.decrypt(type(envelope)(
            ciphertext=envelope.ciphertext[:-1] + bytes([envelope.ciphertext[-1] ^ 1]),
            nonce=envelope.nonce,
            wrapped_dek=envelope.wrapped_dek,
            dek_id=envelope.dek_id,
            aead=envelope.aead,
            format_version=envelope.format_version,
        ), BINDING)
    with pytest.raises(Exception):
        EnvelopeCrypto(bytes(reversed(range(32)))).decrypt(envelope, BINDING)


def test_aad_binds_owner_provider_and_key_metadata() -> None:
    crypto = EnvelopeCrypto(bytes(range(32)))
    envelope = crypto.encrypt("sk-test-secret", BINDING)
    for field, value in (
        ("credential_id", BINDING["credential_id"][:-1] + "f"),
        ("user_id", BINDING["user_id"][:-1] + "0"),
        ("provider_code", "codex"),
        ("kek_version", "2"),
        ("kek_material_id", "b" * 32),
    ):
        with pytest.raises(Exception):
            crypto.decrypt(envelope, {**BINDING, field: value})


def test_local_kek_loading_and_validation(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NEXA_KEK_HEX", (bytes(range(32))).hex())
    provider = LocalKekProvider.from_env()
    assert len(provider.key) == 32
    assert provider.ref == "local"
    assert provider.version == "1"
    assert len(provider.material_id) == 32

    key_file = tmp_path / "kek.bin"
    key_file.write_bytes(bytes(range(32)))
    key_file.chmod(0o600)
    monkeypatch.delenv("NEXA_KEK_HEX")
    monkeypatch.setenv("NEXA_KEK_FILE", str(key_file))
    assert LocalKekProvider.from_env().key == bytes(range(32))

    monkeypatch.delenv("NEXA_KEK_FILE")
    monkeypatch.setenv("NEXA_KEK_HEX", "00")
    with pytest.raises(KekUnavailableError):
        LocalKekProvider.from_env()


def test_masking_and_redaction() -> None:
    assert mask_secret("sk-test-abcdef") == "sk-...cdef"
    assert mask_secret("short") == "***"
    redacted = redact_mapping({
        "id": "credential-1",
        "token": "secret",
        "nested": {"private_key": "secret", "status": "active"},
        "ciphertext": b"secret",
    })
    assert redacted == {"id": "credential-1", "nested": {"status": "active"}}

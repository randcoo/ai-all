from dataclasses import dataclass
import json
import secrets
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class EncryptedEnvelope:
    ciphertext: bytes
    nonce: bytes
    wrapped_dek: bytes
    dek_id: str
    aead: str = "AES-256-GCM"
    format_version: int = 1


def _aad(binding: dict, dek_id: str) -> bytes:
    payload = {
        "credential_id": binding["credential_id"],
        "user_id": binding["user_id"],
        "provider_code": binding["provider_code"],
        "aead": "AES-256-GCM",
        "format_version": 1,
        "dek_id": dek_id,
        "kek_ref": binding["kek_ref"],
        "kek_version": binding["kek_version"],
        "kek_material_id": binding["kek_material_id"],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class EnvelopeCrypto:
    def __init__(self, kek: bytes) -> None:
        if len(kek) != 32:
            raise ValueError("KEK must be exactly 32 bytes")
        self._kek = kek

    def encrypt(self, secret: str, binding: dict) -> EncryptedEnvelope:
        dek = secrets.token_bytes(32)
        nonce = secrets.token_bytes(12)
        dek_id = str(uuid4())
        aad = _aad(binding, dek_id)
        ciphertext = AESGCM(dek).encrypt(nonce, secret.encode(), aad)
        wrap_nonce = secrets.token_bytes(12)
        wrapped_dek = wrap_nonce + AESGCM(self._kek).encrypt(wrap_nonce, dek, aad)
        return EncryptedEnvelope(ciphertext, nonce, wrapped_dek, dek_id)

    def decrypt(self, envelope: EncryptedEnvelope, binding: dict) -> str:
        if len(envelope.wrapped_dek) < 28:
            raise InvalidTag
        wrap_nonce = envelope.wrapped_dek[:12]
        wrapped_ciphertext = envelope.wrapped_dek[12:]
        aad = _aad(binding, envelope.dek_id)
        dek = AESGCM(self._kek).decrypt(wrap_nonce, wrapped_ciphertext, aad)
        return AESGCM(dek).decrypt(envelope.nonce, envelope.ciphertext, aad).decode()

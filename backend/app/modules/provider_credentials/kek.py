from dataclasses import dataclass
import hashlib
import os
from pathlib import Path


class KekUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class LocalKekProvider:
    key: bytes
    ref: str
    version: str

    @property
    def material_id(self) -> str:
        return hashlib.sha256(self.key).hexdigest()[:32]

    @classmethod
    def from_env(cls) -> "LocalKekProvider":
        ref = os.getenv("NEXA_KEK_REF", "local")
        version = os.getenv("NEXA_KEK_VERSION", "1")
        file_path = os.getenv("NEXA_KEK_FILE", "")
        hex_value = os.getenv("NEXA_KEK_HEX", "")
        try:
            if file_path:
                path = Path(file_path)
                if path.stat().st_mode & 0o077:
                    raise KekUnavailableError("KEK file permissions are too broad")
                key = path.read_bytes()
            elif hex_value:
                key = bytes.fromhex(hex_value)
            else:
                raise KekUnavailableError("KEK is not configured")
        except KekUnavailableError:
            raise
        except (OSError, ValueError) as exc:
            raise KekUnavailableError("KEK is unavailable or malformed") from exc
        if len(key) != 32:
            raise KekUnavailableError("KEK must be exactly 32 bytes")
        return cls(key=key, ref=ref, version=version)

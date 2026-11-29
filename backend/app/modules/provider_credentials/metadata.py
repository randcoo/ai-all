import re
from typing import Any


_SENSITIVE_KEY = re.compile(
    r"(^|_)(token|password|secret|ciphertext|nonce|wrapped_dek|dek|kek|private_key|api_key|access_key)($|_)",
    re.IGNORECASE,
)


def mask_secret(secret: str) -> str:
    if len(secret) <= 8:
        return "***"
    return f"{secret[:3]}...{secret[-4:]}"


def redact_mapping(value: dict[str, Any]) -> dict[str, Any]:
    def clean(item: Any) -> Any:
        if isinstance(item, dict):
            return {
                key: clean(nested)
                for key, nested in item.items()
                if not _SENSITIVE_KEY.search(str(key))
            }
        if isinstance(item, list):
            return [clean(nested) for nested in item]
        return item

    return clean(value)

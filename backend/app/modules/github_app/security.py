import hashlib
import hmac
from datetime import datetime, timezone


def verify_signature(body: bytes, signature: str | None, secret: bytes) -> bool:
    if not signature or not signature.startswith('sha256='):
        return False
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature.removeprefix('sha256='), expected)


def is_stale_pr_event(event_timestamp: str, stored_timestamp: datetime) -> bool:
    try:
        event_time = datetime.fromisoformat(event_timestamp.replace('Z', '+00:00'))
        if event_time.tzinfo is None:
            event_time = event_time.replace(tzinfo=timezone.utc)
        return event_time <= stored_timestamp
    except (TypeError, ValueError, AttributeError):
        return True

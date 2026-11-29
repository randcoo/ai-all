from datetime import datetime, timezone
import base64
import csv
import io
import json
from uuid import UUID

import pytest

from app.modules.audit.contracts import audit_csv, decode_cursor, encode_cursor, redact_audit_value
from app.modules.audit.errors import AuditError


def test_cursor_roundtrip_is_stable_and_opaque() -> None:
    created_at = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    event_id = UUID("0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40")

    cursor = encode_cursor(created_at, event_id)

    assert cursor != str(event_id)
    assert decode_cursor(cursor) == (created_at, event_id)
    assert encode_cursor(*decode_cursor(cursor)) == cursor


def test_invalid_cursor_returns_problem_contract() -> None:
    with pytest.raises(AuditError) as caught:
        decode_cursor("not-a-cursor")

    assert caught.value.status == 400
    assert caught.value.code == "audit.cursor_invalid"


def test_cursor_rejects_non_string_ids_as_problem_contract() -> None:
    payload = {"created_at": "2026-11-30T10:00:00+00:00", "id": []}
    cursor = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    with pytest.raises(AuditError) as caught:
        decode_cursor(cursor)
    assert caught.value.code == "audit.cursor_invalid"


def test_redaction_drops_secret_keys_and_masks_secret_values() -> None:
    value = {
        "action": "credential.rotated",
        "metadata": {
            "provider_code": "qoder",
            "api_key": "should-drop",
            "apiKey": "should-drop",
            "headers": {"authorization": "Bearer should-drop"},
            "environment": {"DATABASE_URL": "should-drop"},
            "cookie": "session=should-drop",
            "databaseUrl": "postgresql://user:should-drop@example.com/db",
            "nested": {"token": "should-drop", "status": "active"},
        },
        "note": "prefix ghp_1234567890abcdefghijklmnopqrstuvwxyz suffix",
        "details": "Bearer should-drop and postgresql://user:should-drop@example.com/db",
        "private_key": "-----BEGIN ENCRYPTED PRIVATE KEY-----",
    }

    redacted = redact_audit_value(value)

    assert redacted == {
        "action": "credential.rotated",
        "metadata": {"provider_code": "qoder", "nested": {"status": "active"}},
        "note": "prefix [REDACTED] suffix",
        "details": "Bearer [REDACTED] and postgresql://user:[REDACTED]@example.com/db",
    }


def test_csv_escapes_cells_and_neutralizes_formulas() -> None:
    rows = [
        {
            "id": "event-1",
            "action": "\t=HYPERLINK(\"https://example.com\")",
            "metadata": {"reason": "line one\nline two"},
        },
        {"id": "event-2", "action": "+CMD", "metadata": {}},
        {"id": "event-3", "action": "-1", "metadata": {}},
        {"id": "event-4", "action": "@SUM", "metadata": {}},
    ]

    content = audit_csv(rows)

    parsed = list(csv.reader(io.StringIO(content)))
    assert parsed[0] == ["id", "action", "metadata"]
    assert parsed[1][0] == "event-1"
    assert parsed[1][1].lstrip().startswith("'=")
    assert [row[1][0] for row in parsed[2:]] == ["'", "'", "'"]
    assert json.loads(parsed[1][2])["reason"] == "line one\nline two"

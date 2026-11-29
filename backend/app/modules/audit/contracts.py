import base64
import csv
from datetime import datetime
import io
import json
import re
from typing import Any
from uuid import UUID

from app.modules.audit.errors import AuditError


_SECRET_EXACT = {
    "password", "passwd", "secret", "token", "apikey", "accesstoken", "accesskey",
    "authorization", "cookie", "cookies", "privatekey", "ciphertext", "credential",
    "credentials", "credentialsecret", "credentialciphertext", "databaseurl",
    "connectionstring", "headers", "environment", "env", "envvars",
}
_SECRET_SUFFIX = (
    "password", "passwd", "secret", "token", "apikey", "accesskey", "privatekey",
    "ciphertext", "authorization",
)
_METADATA_ALLOWLIST = {
    "actor", "action", "attempt", "batchsize", "credentialid", "credentialversion",
    "cutoff", "deletedcount", "durationms", "errorcode", "expiresat", "findingid",
    "inputhash", "installationid", "jobid", "keyversion", "maskedhint", "message",
    "note", "outputhash", "providercode", "providercredentialid", "reason", "repaircount",
    "repositoryid", "requestid", "retrycount", "schemaversion", "scope", "securityclass",
    "source", "status", "targetid", "targettype", "taskid", "workspaceid",
}
_SECRET_VALUE = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----"
    r"|\b(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{16,}\b"
    r"|(\bBearer\s+)[A-Za-z0-9._~+/-]{8,}"
    r"|(\b[a-z][a-z0-9+.-]*://[^/\s:@]+:)[^@\s/]+@"
    r"|\b(?:password|passwd|token|api[_-]?key|secret)\s*[:=]\s*[^,\s]+",
    re.IGNORECASE,
)


def _normalized_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def _is_secret_key(key: str) -> bool:
    normalized = _normalized_key(str(key))
    return normalized in _SECRET_EXACT or normalized.endswith(_SECRET_SUFFIX)


def encode_cursor(created_at: datetime, event_id: UUID) -> str:
    payload = {"created_at": created_at.isoformat(), "id": str(event_id)}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if not isinstance(payload, dict) or set(payload) != {"created_at", "id"}:
            raise ValueError("invalid cursor shape")
        if not isinstance(payload["created_at"], str) or not isinstance(payload["id"], str):
            raise ValueError("invalid cursor values")
        created_at = datetime.fromisoformat(payload["created_at"])
        event_id = UUID(payload["id"])
        if created_at.tzinfo is None:
            raise ValueError("cursor timestamp must include timezone")
        return created_at, event_id
    except Exception as exc:
        raise AuditError(400, "audit.cursor_invalid", "Audit cursor is invalid") from exc


def redact_audit_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: redact_audit_value(item)
            for key, item in value.items()
            if not _is_secret_key(key)
        }
    if isinstance(value, list):
        return [redact_audit_value(item) for item in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub(lambda match: (
            f"{match.group(1)}[REDACTED]"
            if match.group(1)
            else f"{match.group(2)}[REDACTED]@"
            if match.group(2)
            else "[REDACTED]"
        ), value)
    return value


def redact_audit_metadata(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: redact_audit_value(item)
            for key, item in value.items()
            if _normalized_key(str(key)) in _METADATA_ALLOWLIST
        }
    return redact_audit_value(value)


def audit_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    fieldnames = list(rows[0])
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        safe_row = {}
        for field in fieldnames:
            value = row.get(field)
            if isinstance(value, (dict, list)):
                redactor = redact_audit_metadata if _normalized_key(field) == "metadata" else redact_audit_value
                value = json.dumps(redactor(value), sort_keys=True, separators=(",", ":"))
            text = "" if value is None else str(value)
            if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
                text = "'" + text.lstrip(" \t\r\n")
            safe_row[field] = text
        writer.writerow(safe_row)
    return output.getvalue()

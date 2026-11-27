import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.config import API_KEY, SQLITE_PATH
from app.models import ReviewRequest

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    request_json TEXT NOT NULL,
    result TEXT,
    error TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    comment_status TEXT,
    comment_error TEXT,
    comment_url TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_created
ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS idempotency (
    key_hash TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    Path(SQLITE_PATH).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(SQLITE_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db() -> None:
    with _connect() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(_SCHEMA)
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(jobs)")
        }
        for column in ("comment_status", "comment_error", "comment_url"):
            if column not in columns:
                connection.execute(f"ALTER TABLE jobs ADD COLUMN {column} TEXT")


def create_job(payload: ReviewRequest, idempotency_key: str | None = None) -> str:
    job_id = str(uuid.uuid4())
    now = _now()
    key_hash = None
    if idempotency_key:
        key_hash = hashlib.sha256(
            f"{API_KEY}:{idempotency_key}".encode()
        ).hexdigest()

    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        if key_hash:
            existing = connection.execute(
                "SELECT job_id FROM idempotency WHERE key_hash = ?",
                (key_hash,),
            ).fetchone()
            if existing:
                return existing["job_id"]

        connection.execute(
            """
            INSERT INTO jobs (
                id, status, request_json, created_at, updated_at
            ) VALUES (?, 'queued', ?, ?, ?)
            """,
            (job_id, payload.model_dump_json(), now, now),
        )
        if key_hash:
            connection.execute(
                """
                INSERT INTO idempotency (key_hash, job_id, created_at)
                VALUES (?, ?, ?)
                """,
                (key_hash, job_id, now),
            )

    return job_id


def get_job(job_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM jobs WHERE id = ?",
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    job = dict(row)
    job["request"] = json.loads(job.pop("request_json"))
    return job


def update_job(job_id: str, **fields) -> None:
    allowed = {
        "status",
        "result",
        "error",
        "started_at",
        "finished_at",
        "comment_status",
        "comment_error",
        "comment_url",
    }
    values = {key: value for key, value in fields.items() if key in allowed}
    values["updated_at"] = _now()
    assignments = ", ".join(f"{key} = ?" for key in values)
    with _connect() as connection:
        connection.execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            (*values.values(), job_id),
        )


def claim_next_job() -> dict | None:
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            """
            SELECT * FROM jobs
            WHERE status = 'queued'
            ORDER BY created_at, rowid
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        now = _now()
        connection.execute(
            """
            UPDATE jobs
            SET status = 'running',
                started_at = ?,
                updated_at = ?,
                attempts = attempts + 1
            WHERE id = ?
            """,
            (now, now, row["id"]),
        )
    job = dict(row)
    job["status"] = "running"
    job["request"] = json.loads(job.pop("request_json"))
    return job


def requeue_running_jobs() -> None:
    with _connect() as connection:
        connection.execute(
            """
            UPDATE jobs
            SET status = 'queued',
                started_at = NULL,
                updated_at = ?,
                error = 'requeued after worker restart'
            WHERE status = 'running'
            """,
            (_now(),),
        )

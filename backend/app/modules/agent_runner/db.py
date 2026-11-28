import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from app.core.config import API_KEY, SQLITE_PATH
from app.modules.agent_runner.models import ReviewRequest
from app.modules.agent_runner.reviews import StructuredReview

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
    comment_url TEXT,
    summary TEXT,
    raw_output TEXT,
    review_status TEXT NOT NULL DEFAULT 'pending',
    request_changes_review_id INTEGER,
    request_changes_review_url TEXT,
    request_changes_review_event TEXT,
    request_changes_review_fallback TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_created
ON jobs(status, created_at);

CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    line INTEGER NOT NULL,
    side TEXT NOT NULL DEFAULT 'RIGHT',
    body TEXT NOT NULL,
    suggestion TEXT NOT NULL,
    translations_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    reviewer_note TEXT,
    github_comment_id INTEGER,
    github_comment_url TEXT,
    publish_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_findings_job_status
ON findings(job_id, status);

CREATE INDEX IF NOT EXISTS idx_findings_job_severity
ON findings(job_id, severity);

CREATE TABLE IF NOT EXISTS idempotency (
    key_hash TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS poll_state (
    repository TEXT PRIMARY KEY,
    etag TEXT,
    page_state TEXT,
    last_polled_at TEXT,
    backoff_until TEXT,
    last_status INTEGER
);

CREATE TABLE IF NOT EXISTS pull_request_state (
    repository TEXT NOT NULL,
    pr_number INTEGER NOT NULL,
    head_sha TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (repository, pr_number)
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
        migrations = {
            "comment_status": "TEXT",
            "comment_error": "TEXT",
            "comment_url": "TEXT",
            "summary": "TEXT",
            "raw_output": "TEXT",
            "review_status": "TEXT NOT NULL DEFAULT 'pending'",
            "request_changes_review_id": "INTEGER",
            "request_changes_review_url": "TEXT",
            "request_changes_review_event": "TEXT",
            "request_changes_review_fallback": "TEXT",
        }
        for column, definition in migrations.items():
            if column not in columns:
                connection.execute(
                    f"ALTER TABLE jobs ADD COLUMN {column} {definition}"
                )
        finding_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(findings)")
        }
        if "translations_json" not in finding_columns:
            connection.execute(
                "ALTER TABLE findings ADD COLUMN translations_json TEXT"
            )
        poll_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(poll_state)")
        }
        if "page_state" not in poll_columns:
            connection.execute("ALTER TABLE poll_state ADD COLUMN page_state TEXT")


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
        "summary",
        "raw_output",
        "review_status",
        "request_changes_review_id",
        "request_changes_review_url",
        "request_changes_review_event",
        "request_changes_review_fallback",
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


def list_jobs(limit: int = 100) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT
                j.*,
                COUNT(f.id) AS finding_count,
                COALESCE(SUM(CASE WHEN f.severity = 'P0' THEN 1 ELSE 0 END), 0) AS p0_count,
                COALESCE(SUM(CASE WHEN f.severity = 'P1' THEN 1 ELSE 0 END), 0) AS p1_count,
                COALESCE(SUM(CASE WHEN f.severity = 'P2' THEN 1 ELSE 0 END), 0) AS p2_count,
                COALESCE(SUM(CASE WHEN f.severity = 'P3' THEN 1 ELSE 0 END), 0) AS p3_count,
                COALESCE(SUM(CASE WHEN f.status = 'pending' THEN 1 ELSE 0 END), 0) AS pending_count,
                COALESCE(SUM(CASE WHEN f.status = 'approved' THEN 1 ELSE 0 END), 0) AS approved_count,
                COALESCE(SUM(CASE WHEN f.status = 'changes_requested' THEN 1 ELSE 0 END), 0) AS changes_requested_count,
                COALESCE(SUM(CASE WHEN f.status = 'published' THEN 1 ELSE 0 END), 0) AS published_count,
                COALESCE(SUM(CASE WHEN f.status = 'failed' THEN 1 ELSE 0 END), 0) AS failed_count
            FROM jobs j
            LEFT JOIN findings f ON f.job_id = j.id
            GROUP BY j.id
            ORDER BY j.created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    jobs = []
    for row in rows:
        job = dict(row)
        job["request"] = json.loads(job.pop("request_json"))
        jobs.append(job)
    return jobs


def _finding_from_row(row: sqlite3.Row) -> dict:
    finding = dict(row)
    translations = finding.pop("translations_json", None)
    finding["translations"] = json.loads(translations) if translations else None
    return finding


def list_findings(job_id: str) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT * FROM findings
            WHERE job_id = ?
            ORDER BY
                CASE severity
                    WHEN 'P0' THEN 0
                    WHEN 'P1' THEN 1
                    WHEN 'P2' THEN 2
                    WHEN 'P3' THEN 3
                    ELSE 4
                END,
                created_at,
                id
            """,
            (job_id,),
        ).fetchall()
    return [_finding_from_row(row) for row in rows]


def get_job_detail(job_id: str) -> dict | None:
    job = get_job(job_id)
    if job is None:
        return None
    findings = list_findings(job_id)
    job["findings"] = findings
    job["finding_count"] = len(findings)
    job["p0_count"] = sum(finding["severity"] == "P0" for finding in findings)
    job["p1_count"] = sum(finding["severity"] == "P1" for finding in findings)
    job["p2_count"] = sum(finding["severity"] == "P2" for finding in findings)
    job["p3_count"] = sum(finding["severity"] == "P3" for finding in findings)
    job["pending_count"] = sum(finding["status"] == "pending" for finding in findings)
    job["approved_count"] = sum(finding["status"] == "approved" for finding in findings)
    job["changes_requested_count"] = sum(
        finding["status"] == "changes_requested" for finding in findings
    )
    job["published_count"] = sum(finding["status"] == "published" for finding in findings)
    job["failed_count"] = sum(finding["status"] == "failed" for finding in findings)
    return job


def get_finding(finding_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM findings WHERE id = ?",
            (finding_id,),
        ).fetchone()
    return _finding_from_row(row) if row is not None else None


def save_review_result(
    job_id: str,
    review: StructuredReview,
    raw_output: str,
) -> None:
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM findings WHERE job_id = ?", (job_id,))
        connection.execute(
            """
            UPDATE jobs
            SET status = 'completed',
                result = ?,
                summary = ?,
                raw_output = ?,
                review_status = 'awaiting_review',
                finished_at = ?,
                updated_at = ?,
                error = NULL
            WHERE id = ?
            """,
            (raw_output, review.summary, raw_output, now, now, job_id),
        )
        for finding in review.findings:
            connection.execute(
                """
                INSERT INTO findings (
                    id, job_id, severity, title, path, line, side, body,
                    suggestion, translations_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    job_id,
                    finding.severity,
                    finding.title,
                    finding.path,
                    finding.line,
                    finding.side,
                    finding.body,
                    finding.suggestion,
                    (
                        json.dumps(
                            {
                                language: localized.model_dump()
                                for language, localized in finding.translations.items()
                            },
                            ensure_ascii=False,
                        )
                        if finding.translations
                        else None
                    ),
                    now,
                    now,
                ),
            )


def update_finding(finding_id: str, **fields) -> dict | None:
    allowed = {
        "severity",
        "title",
        "path",
        "line",
        "side",
        "body",
        "suggestion",
        "reviewer_note",
    }
    values = {key: value for key, value in fields.items() if key in allowed}
    if not values:
        return get_finding(finding_id)
    if {"title", "body", "suggestion"}.intersection(values):
        values["translations_json"] = None

    now = _now()
    values["status"] = "pending"
    values["updated_at"] = now
    assignments = ", ".join(f"{key} = ?" for key in values)
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT job_id, status FROM findings WHERE id = ?",
            (finding_id,),
        ).fetchone()
        if row is None:
            return None
        if row["status"] in {"publishing", "published"}:
            raise ValueError("published or publishing findings are read-only")
        connection.execute(
            f"UPDATE findings SET {assignments} WHERE id = ?",
            (*values.values(), finding_id),
        )
        job_id = row["job_id"]

    refresh_job_review_status(job_id)
    update_job(
        job_id,
        request_changes_review_id=None,
        request_changes_review_url=None,
        request_changes_review_event=None,
        request_changes_review_fallback=None,
    )
    return get_finding(finding_id)


def set_finding_decision(
    finding_id: str,
    decision: Literal["approved", "rejected", "request_changes"],
    reviewer_note: str | None = None,
) -> dict | None:
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT job_id, status FROM findings WHERE id = ?",
            (finding_id,),
        ).fetchone()
        if row is None:
            return None
        if row["status"] in {"publishing", "published"}:
            raise ValueError("published or publishing findings are read-only")
        status = "changes_requested" if decision == "request_changes" else decision
        connection.execute(
            """
            UPDATE findings
            SET status = ?, reviewer_note = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, reviewer_note, now, finding_id),
        )
        job_id = row["job_id"]

    if decision == "request_changes":
        update_job(
            job_id,
            request_changes_review_id=None,
            request_changes_review_url=None,
            request_changes_review_event=None,
            request_changes_review_fallback=None,
        )
    refresh_job_review_status(job_id)
    return get_finding(finding_id)


def claim_findings_for_publish(job_id: str) -> list[dict]:
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        rows = connection.execute(
            """
            SELECT * FROM findings
            WHERE job_id = ? AND status = 'approved'
            ORDER BY
                CASE severity
                    WHEN 'P0' THEN 0
                    WHEN 'P1' THEN 1
                    WHEN 'P2' THEN 2
                    WHEN 'P3' THEN 3
                    ELSE 4
                END,
                id
            """,
            (job_id,),
        ).fetchall()
        for row in rows:
            connection.execute(
                """
                UPDATE findings
                SET status = 'publishing', updated_at = ?
                WHERE id = ? AND status = 'approved'
                """,
                (now, row["id"]),
            )
    findings = [_finding_from_row(row) for row in rows]
    for finding in findings:
        finding["status"] = "publishing"
    return findings


def claim_finding_for_publish(finding_id: str) -> dict | None:
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM findings WHERE id = ? AND status = 'approved'",
            (finding_id,),
        ).fetchone()
        if row is None:
            return None
        connection.execute(
            """
            UPDATE findings
            SET status = 'publishing', updated_at = ?
            WHERE id = ? AND status = 'approved'
            """,
            (now, finding_id),
        )
    finding = _finding_from_row(row)
    finding["status"] = "publishing"
    return finding


def mark_finding_published(
    finding_id: str,
    github_comment_id: int,
    github_comment_url: str,
) -> None:
    with _connect() as connection:
        connection.execute(
            """
            UPDATE findings
            SET status = 'published',
                github_comment_id = ?,
                github_comment_url = ?,
                publish_error = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (github_comment_id, github_comment_url, _now(), finding_id),
        )


def mark_finding_publish_failed(finding_id: str, error: str) -> None:
    with _connect() as connection:
        connection.execute(
            """
            UPDATE findings
            SET status = 'failed', publish_error = ?, updated_at = ?
            WHERE id = ?
            """,
            (error[:4000], _now(), finding_id),
        )


def retry_failed_findings(job_id: str) -> int:
    with _connect() as connection:
        cursor = connection.execute(
            """
            UPDATE findings
            SET status = 'approved', publish_error = NULL, updated_at = ?
            WHERE job_id = ? AND status = 'failed'
            """,
            (_now(), job_id),
        )
        count = cursor.rowcount
    refresh_job_review_status(job_id)
    return count


def refresh_job_review_status(job_id: str) -> None:
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM findings
            WHERE job_id = ?
            GROUP BY status
            """,
            (job_id,),
        ).fetchall()

    counts = {row["status"]: row["count"] for row in rows}
    total = sum(counts.values())
    if total == 0:
        review_status = "awaiting_review"
    elif counts.get("failed", 0) > 0:
        review_status = "partial_failed"
    elif counts.get("published", 0) == total:
        review_status = "published"
    elif counts.get("pending", 0) > 0:
        review_status = "awaiting_review"
    elif counts.get("changes_requested", 0) > 0:
        review_status = "changes_requested"
    else:
        review_status = "approved"

    update_job(job_id, review_status=review_status)


def recover_interrupted_publications() -> None:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT DISTINCT job_id FROM findings WHERE status = 'publishing'"
        ).fetchall()
        connection.execute(
            """
            UPDATE findings
            SET status = 'failed',
                publish_error = 'publisher restarted before completion',
                updated_at = ?
            WHERE status = 'publishing'
            """,
            (_now(),),
        )
    for row in rows:
        refresh_job_review_status(row["job_id"])


def get_poll_state(repository: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute(
            "SELECT * FROM poll_state WHERE repository = ?",
            (repository,),
        ).fetchone()
    return dict(row) if row is not None else None


def update_poll_state(repository: str, **fields) -> None:
    allowed = {"etag", "page_state", "last_polled_at", "backoff_until", "last_status"}
    values = {key: value for key, value in fields.items() if key in allowed}
    if not values:
        return
    assignments = ", ".join(f"{key} = ?" for key in values)
    with _connect() as connection:
        connection.execute(
            f"""
            INSERT INTO poll_state (repository, {', '.join(values)})
            VALUES (?, {', '.join('?' for _ in values)})
            ON CONFLICT(repository) DO UPDATE SET
                {', '.join(f'{key} = excluded.{key}' for key in values)}
            """,
            (repository, *values.values()),
        )


def get_pr_head(repository: str, pr_number: int) -> str | None:
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT head_sha FROM pull_request_state
            WHERE repository = ? AND pr_number = ?
            """,
            (repository, pr_number),
        ).fetchone()
    return row["head_sha"] if row is not None else None


def replace_pull_request_states(
    repository: str,
    states: list[tuple[int, str]],
) -> None:
    now = _now()
    with _connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "DELETE FROM pull_request_state WHERE repository = ?",
            (repository,),
        )
        connection.executemany(
            """
            INSERT INTO pull_request_state (
                repository, pr_number, head_sha, updated_at
            ) VALUES (?, ?, ?, ?)
            """,
            [(repository, number, head_sha, now) for number, head_sha in states],
        )

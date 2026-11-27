import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import app.db as db
from app.models import ReviewRequest


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "SQLITE_PATH", str(tmp_path / "reviews.db"))
    monkeypatch.setattr(db, "API_KEY", "test-key")
    db.init_db()


def _request(pr_number: int = 7825) -> ReviewRequest:
    return ReviewRequest(
        repository="openai/codex",
        pr_number=pr_number,
        base_branch="main",
    )


def test_create_and_get_job(database) -> None:
    job_id = db.create_job(_request())

    job = db.get_job(job_id)

    assert job["id"] == job_id
    assert job["status"] == "queued"
    assert job["request"]["repository"] == "openai/codex"
    assert job["request"]["pr_number"] == 7825


def test_idempotency_key_returns_same_job(database) -> None:
    first = db.create_job(_request(1), "request-1")
    second = db.create_job(_request(2), "request-1")

    assert first == second


def test_claim_marks_job_running(database) -> None:
    job_id = db.create_job(_request())

    claimed = db.claim_next_job()

    assert claimed["id"] == job_id
    assert claimed["status"] == "running"
    assert db.get_job(job_id)["status"] == "running"
    assert db.claim_next_job() is None


def test_concurrent_claims_are_unique(database) -> None:
    first = db.create_job(_request(1))
    second = db.create_job(_request(2))

    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs = list(executor.map(lambda _: db.claim_next_job(), range(2)))

    assert {job["id"] for job in jobs} == {first, second}


def test_requeue_running_job(database) -> None:
    job_id = db.create_job(_request())
    db.claim_next_job()

    db.requeue_running_jobs()

    job = db.get_job(job_id)
    assert job["status"] == "queued"
    assert job["started_at"] is None


def test_init_db_migrates_existing_jobs_table(database) -> None:
    with sqlite3.connect(db.SQLITE_PATH) as connection:
        connection.execute("ALTER TABLE jobs RENAME TO jobs_old")
        connection.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                request_json TEXT NOT NULL,
                result TEXT,
                error TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            )
            """
        )

    db.init_db()

    with sqlite3.connect(db.SQLITE_PATH) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(jobs)")
        }
    assert {"comment_status", "comment_error", "comment_url"} <= columns


def test_update_job_persists_comment_metadata(database) -> None:
    job_id = db.create_job(_request())

    db.update_job(
        job_id,
        comment_status="posted",
        comment_url="https://github.com/comment/1",
        comment_error=None,
    )

    job = db.get_job(job_id)
    assert job["comment_status"] == "posted"
    assert job["comment_url"] == "https://github.com/comment/1"
    assert job["comment_error"] is None

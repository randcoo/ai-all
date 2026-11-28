import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import app.modules.agent_runner.db as db
from app.modules.agent_runner.models import ReviewRequest
from app.modules.agent_runner.reviews import FindingInput, StructuredReview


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
    assert {"request_changes_review_event", "request_changes_review_fallback"} <= columns
    with sqlite3.connect(db.SQLITE_PATH) as connection:
        finding_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(findings)")
        }
    assert "translations_json" in finding_columns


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


def test_save_review_result_persists_findings_and_counts(database) -> None:
    job_id = db.create_job(_request())
    review = StructuredReview(
        summary="One finding.",
        findings=[
            FindingInput(
                severity="P1",
                title="Validate input",
                path="src/api.py",
                line=12,
                body="Input is not validated.",
                suggestion="Validate before use.",
                translations={
                    "zh": {
                        "title": "验证输入",
                        "body": "输入未验证。",
                        "suggestion": "使用前验证。",
                    }
                },
            )
        ],
    )

    db.save_review_result(job_id, review, '{"summary":"One finding."}')

    job = db.list_jobs()[0]
    assert job["status"] == "completed"
    assert job["review_status"] == "awaiting_review"
    assert job["finding_count"] == 1
    assert job["p1_count"] == 1
    detail = db.get_job_detail(job_id)
    assert detail["findings"][0]["status"] == "pending"
    assert detail["finding_count"] == 1
    assert detail["p1_count"] == 1
    assert detail["pending_count"] == 1
    assert detail["approved_count"] == 0
    assert detail["changes_requested_count"] == 0
    assert detail["findings"][0]["translations"]["zh"]["title"] == "验证输入"


def test_finding_decisions_and_publish_claim_are_atomic(database) -> None:
    job_id = db.create_job(_request())
    review = StructuredReview(
        summary="Two findings.",
        findings=[
            FindingInput(
                severity="P1",
                title="First",
                path="src/a.py",
                line=1,
                body="First body.",
                suggestion="First fix.",
            ),
            FindingInput(
                severity="P2",
                title="Second",
                path="src/b.py",
                line=2,
                body="Second body.",
                suggestion="Second fix.",
            ),
        ],
    )
    db.save_review_result(job_id, review, "{}")
    findings = db.list_findings(job_id)
    db.set_finding_decision(findings[0]["id"], "approved")
    db.set_finding_decision(findings[1]["id"], "rejected")

    detail = db.get_job_detail(job_id)
    assert detail["approved_count"] == 1
    assert detail["pending_count"] == 0
    assert detail["failed_count"] == 0

    claimed = db.claim_findings_for_publish(job_id)

    assert [item["id"] for item in claimed] == [findings[0]["id"]]
    assert db.claim_findings_for_publish(job_id) == []
    db.mark_finding_published(findings[0]["id"], 10, "https://github.com/comment/10")
    assert db.get_finding(findings[0]["id"])["status"] == "published"


def test_request_changes_decision_updates_review_status(database) -> None:
    job_id = db.create_job(_request())
    review = StructuredReview(
        summary="One finding.",
        findings=[
            FindingInput(
                severity="P1",
                title="First",
                path="src/a.py",
                line=1,
                body="First body.",
                suggestion="First fix.",
            )
        ],
    )
    db.save_review_result(job_id, review, "{}")
    finding = db.list_findings(job_id)[0]

    db.set_finding_decision(finding["id"], "request_changes", "Please fix this.")

    detail = db.get_job_detail(job_id)
    assert detail["findings"][0]["status"] == "changes_requested"
    assert detail["changes_requested_count"] == 1
    assert detail["review_status"] == "changes_requested"

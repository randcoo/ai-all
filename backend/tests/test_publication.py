import pytest

import app.modules.agent_runner.db as db
import app.modules.agent_runner.publication as publication
from app.modules.agent_runner.models import ReviewRequest
from app.modules.agent_runner.reviews import FindingInput, StructuredReview


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "SQLITE_PATH", str(tmp_path / "nexa.db"))
    monkeypatch.setattr(db, "API_KEY", "test-key")
    db.init_db()


def _review() -> StructuredReview:
    return StructuredReview(
        summary="Two findings.",
        findings=[
            FindingInput(
                severity="P1",
                title="First issue",
                path="src/auth.py",
                line=42,
                body="First problem.",
                suggestion="First fix.",
                translations={
                    "zh": {
                        "title": "第一个问题",
                        "body": "第一个问题描述。",
                        "suggestion": "第一个修复建议。",
                    },
                    "ko": {
                        "title": "첫 번째 문제",
                        "body": "첫 번째 문제 설명입니다.",
                        "suggestion": "첫 번째 수정 제안입니다.",
                    },
                },
            ),
            FindingInput(
                severity="P2",
                title="Second issue",
                path="src/db.py",
                line=10,
                body="Second problem.",
                suggestion="Second fix.",
            ),
        ],
    )


def _job() -> str:
    job_id = db.create_job(
        ReviewRequest(
            repository="openai/codex",
            pr_number=7825,
            head_sha="a" * 40,
        )
    )
    db.save_review_result(job_id, _review(), '{"summary":"Two findings."}')
    return job_id


def test_publish_only_sends_approved_findings(database, monkeypatch) -> None:
    job_id = _job()
    findings = db.list_findings(job_id)
    db.set_finding_decision(findings[0]["id"], "approved")
    db.set_finding_decision(findings[1]["id"], "rejected")
    captured = []

    def fake_post(**kwargs):
        captured.append(kwargs)
        return {"id": 123, "html_url": "https://github.com/comment/123"}

    monkeypatch.setattr(publication, "post_pull_request_inline_comment", fake_post)

    result = publication.publish_approved_findings(job_id)

    assert result == {"claimed": 1, "published": 1, "failed": 0}
    assert len(captured) == 1
    assert captured[0]["path"] == "src/auth.py"
    assert captured[0]["commit_id"] == "a" * 40
    assert "<!-- nexa-agent-runner:finding:" in captured[0]["body"]
    statuses = {item["status"] for item in db.list_findings(job_id)}
    assert statuses == {"published", "rejected"}


def test_failed_publication_can_be_retried(database, monkeypatch) -> None:
    job_id = _job()
    finding = db.list_findings(job_id)[0]
    db.set_finding_decision(finding["id"], "approved")

    def fail_post(**kwargs):
        raise RuntimeError("GitHub unavailable")

    monkeypatch.setattr(publication, "post_pull_request_inline_comment", fail_post)
    first = publication.publish_approved_findings(job_id)

    assert first["failed"] == 1
    assert db.get_job(job_id)["review_status"] == "partial_failed"
    assert db.list_findings(job_id)[0]["publish_error"] == "GitHub unavailable"

    def success_post(**kwargs):
        return {"id": 124, "html_url": "https://github.com/comment/124"}

    monkeypatch.setattr(publication, "post_pull_request_inline_comment", success_post)
    second = publication.retry_and_publish_failed_findings(job_id)

    assert second["retried"] == 1
    assert second["published"] == 1
    assert db.list_findings(job_id)[0]["status"] == "published"


def test_publish_requires_completed_job_and_head_sha(database) -> None:
    job_id = db.create_job(ReviewRequest(repository="openai/codex", pr_number=1))

    with pytest.raises(ValueError, match="must complete"):
        publication.publish_approved_findings(job_id)


def test_publish_uses_selected_language(database, monkeypatch) -> None:
    job_id = _job()
    finding = db.list_findings(job_id)[0]
    db.set_finding_decision(finding["id"], "approved")
    captured = []

    def fake_post(**kwargs):
        captured.append(kwargs)
        return {"id": 125, "html_url": "https://github.com/comment/125"}

    monkeypatch.setattr(publication, "post_pull_request_inline_comment", fake_post)

    publication.publish_approved_findings(job_id, "zh")

    assert "第一个问题" in captured[0]["body"]
    assert "**建议**" in captured[0]["body"]
    assert "src/auth.py" not in captured[0]["body"]


def test_approve_and_publish_only_one_finding(database, monkeypatch) -> None:
    job_id = _job()
    findings = db.list_findings(job_id)
    captured = []

    def fake_post(**kwargs):
        captured.append(kwargs)
        return {"id": 126, "html_url": "https://github.com/comment/126"}

    monkeypatch.setattr(publication, "post_pull_request_inline_comment", fake_post)

    result = publication.approve_and_publish_finding(findings[0]["id"], "ko")

    assert result == {"claimed": 1, "published": 1, "failed": 0}
    assert len(captured) == 1
    assert "첫 번째 문제" in captured[0]["body"]
    assert [item["status"] for item in db.list_findings(job_id)] == [
        "published",
        "pending",
    ]


def test_request_changes_posts_review_once(database, monkeypatch) -> None:
    job_id = _job()
    finding = db.list_findings(job_id)[0]
    db.set_finding_decision(finding["id"], "request_changes")
    captured = []

    def fake_review(**kwargs):
        captured.append(kwargs)
        return {"id": 77, "html_url": "https://github.com/review/77"}

    monkeypatch.setattr(
        publication,
        "post_pull_request_review_request_changes",
        fake_review,
    )
    monkeypatch.setattr(
        publication,
        "is_self_authored_pull_request",
        lambda repository, pr_number: False,
    )

    first = publication.request_changes(job_id, "zh")
    second = publication.request_changes(job_id, "zh")

    assert first["id"] == 77
    assert first["already_requested"] is False
    assert second["already_requested"] is True
    assert len(captured) == 1
    assert "第一个问题" in captured[0]["body"]
    assert captured[0]["commit_id"] == "a" * 40
    assert captured[0]["event"] == "REQUEST_CHANGES"
    assert first["fallback"] is None


def test_self_authored_request_changes_falls_back_to_comment_review(
    database,
    monkeypatch,
) -> None:
    job_id = _job()
    finding = db.list_findings(job_id)[0]
    db.set_finding_decision(finding["id"], "request_changes")
    captured = []

    def fake_review(**kwargs):
        captured.append(kwargs)
        return {"id": 78, "html_url": "https://github.com/review/78"}

    monkeypatch.setattr(
        publication,
        "post_pull_request_review_request_changes",
        fake_review,
    )
    monkeypatch.setattr(
        publication,
        "is_self_authored_pull_request",
        lambda repository, pr_number: True,
    )

    result = publication.request_changes(job_id, "zh")

    assert result["event"] == "COMMENT"
    assert result["fallback"] == "self_authored_comment"
    assert captured[0]["event"] == "COMMENT"
    assert "不允许对自己创建的 PR" in captured[0]["body"]
    assert db.get_job(job_id)["request_changes_review_fallback"] == (
        "self_authored_comment"
    )
    second = publication.request_changes(job_id, "zh")
    assert second["already_requested"] is True
    assert second["event"] == "COMMENT"
    assert second["fallback"] == "self_authored_comment"
    assert len(captured) == 1

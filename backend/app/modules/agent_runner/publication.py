from app.modules.agent_runner.db import (
    claim_finding_for_publish,
    claim_findings_for_publish,
    get_finding,
    get_job,
    list_findings,
    mark_finding_publish_failed,
    mark_finding_published,
    refresh_job_review_status,
    retry_failed_findings,
    set_finding_decision,
    update_job,
)
from app.modules.agent_runner.github import (
    build_finding_comment,
    build_request_changes_body,
    build_self_authored_review_body,
    is_self_authored_pull_request,
    post_pull_request_inline_comment,
    post_pull_request_review_request_changes,
)
from app.modules.agent_runner.reviews import ReviewLanguage


def _publication_job(job_id: str) -> dict:
    job = get_job(job_id)
    if job is None:
        raise LookupError("Review job not found")
    if job["status"] != "completed":
        raise ValueError("Review job must complete before publishing findings")
    if not job["request"].get("head_sha"):
        raise ValueError("head_sha is required to publish reviews or comments")
    return job


def _publish_claim(job: dict, finding: dict, language: ReviewLanguage) -> dict:
    try:
        comment = post_pull_request_inline_comment(
            repository=job["request"]["repository"],
            pr_number=job["request"]["pr_number"],
            commit_id=job["request"]["head_sha"],
            path=finding["path"],
            line=finding["line"],
            side=finding["side"],
            body=build_finding_comment(finding, language),
        )
    except Exception as exc:
        mark_finding_publish_failed(finding["id"], str(exc))
        return {"published": 0, "failed": 1}
    mark_finding_published(
        finding["id"],
        github_comment_id=comment["id"],
        github_comment_url=comment["html_url"],
    )
    return {"published": 1, "failed": 0}


def publish_approved_findings(
    job_id: str,
    language: ReviewLanguage = "en",
) -> dict:
    job = _publication_job(job_id)
    findings = claim_findings_for_publish(job_id)
    published = 0
    failed = 0
    for finding in findings:
        result = _publish_claim(job, finding, language)
        published += result["published"]
        failed += result["failed"]

    refresh_job_review_status(job_id)
    return {"claimed": len(findings), "published": published, "failed": failed}


def approve_and_publish_finding(
    finding_id: str,
    language: ReviewLanguage = "en",
) -> dict:
    finding = get_finding(finding_id)
    if finding is None:
        raise LookupError("Finding not found")
    if finding["status"] == "published":
        raise ValueError("Finding is already published")
    if finding["status"] != "approved":
        finding = set_finding_decision(finding_id, decision="approved")
    job = _publication_job(finding["job_id"])
    claimed = claim_finding_for_publish(finding_id)
    if claimed is None:
        raise ValueError("Finding is not available for publication")
    result = _publish_claim(job, claimed, language)
    refresh_job_review_status(finding["job_id"])
    return {"claimed": 1, **result}


def request_changes(job_id: str, language: ReviewLanguage = "en") -> dict:
    job = _publication_job(job_id)
    if job.get("request_changes_review_id"):
        return {
            "id": job["request_changes_review_id"],
            "html_url": job["request_changes_review_url"],
            "event": job.get("request_changes_review_event") or "REQUEST_CHANGES",
            "fallback": job.get("request_changes_review_fallback"),
            "already_requested": True,
        }
    findings = [
        finding
        for finding in list_findings(job_id)
        if finding["status"] == "changes_requested"
    ]
    if not findings:
        raise ValueError("No findings are marked as changes requested")
    self_authored = is_self_authored_pull_request(
        job["request"]["repository"],
        job["request"]["pr_number"],
    )
    event = "COMMENT" if self_authored else "REQUEST_CHANGES"
    body = build_request_changes_body(job_id, findings, language)
    if self_authored:
        body = build_self_authored_review_body(body, language)
    review = post_pull_request_review_request_changes(
        repository=job["request"]["repository"],
        pr_number=job["request"]["pr_number"],
        commit_id=job["request"]["head_sha"],
        body=body,
        event=event,
    )
    fallback = "self_authored_comment" if self_authored else None
    update_job(
        job_id,
        request_changes_review_id=review["id"],
        request_changes_review_url=review["html_url"],
        request_changes_review_event=event,
        request_changes_review_fallback=fallback,
    )
    return {
        **review,
        "event": event,
        "fallback": fallback,
        "already_requested": False,
    }


def retry_and_publish_failed_findings(
    job_id: str,
    language: ReviewLanguage = "en",
) -> dict:
    retried = retry_failed_findings(job_id)
    result = publish_approved_findings(job_id, language)
    result["retried"] = retried
    return result

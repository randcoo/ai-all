from app.modules.agent_runner.db import (
    claim_findings_for_publish,
    get_job,
    mark_finding_publish_failed,
    mark_finding_published,
    refresh_job_review_status,
    retry_failed_findings,
)
from app.modules.agent_runner.github import (
    build_finding_comment,
    post_pull_request_inline_comment,
)


def publish_approved_findings(job_id: str) -> dict:
    job = get_job(job_id)
    if job is None:
        raise LookupError("Review job not found")
    if job["status"] != "completed":
        raise ValueError("Review job must complete before publishing findings")

    head_sha = job["request"].get("head_sha")
    if not head_sha:
        raise ValueError("head_sha is required to publish inline comments")

    findings = claim_findings_for_publish(job_id)
    published = 0
    failed = 0
    for finding in findings:
        try:
            comment = post_pull_request_inline_comment(
                repository=job["request"]["repository"],
                pr_number=job["request"]["pr_number"],
                commit_id=head_sha,
                path=finding["path"],
                line=finding["line"],
                side=finding["side"],
                body=build_finding_comment(finding),
            )
        except Exception as exc:
            mark_finding_publish_failed(finding["id"], str(exc))
            failed += 1
        else:
            mark_finding_published(
                finding["id"],
                github_comment_id=comment["id"],
                github_comment_url=comment["html_url"],
            )
            published += 1

    refresh_job_review_status(job_id)
    return {"claimed": len(findings), "published": published, "failed": failed}


def retry_and_publish_failed_findings(job_id: str) -> dict:
    retried = retry_failed_findings(job_id)
    result = publish_approved_findings(job_id)
    result["retried"] = retried
    return result

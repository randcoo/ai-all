from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, insert, select, update

from app.db import schema as domain
from app.modules.agent_runner.remediation import RemediationError, RemediationService


class FakeGitHub:
    def __init__(self):
        self.calls = []
        self.head = None
        self.checks = {"ci": "success"}
        self.state = "open"
        self.merged = False
        self.pr_body = "<!-- nexa:remediation -->"
        self.confirm_merge = True

    def create_branch(self, repository_id, branch_name, source_sha):
        self.calls.append(("branch", branch_name, source_sha))

    def create_remediation_commit(self, repository_id, branch_name, parent_sha, files, message):
        self.calls.append(("commit", parent_sha, files))
        self.head = ("a" if len(self.calls) < 3 else "b") * 40
        return self.head

    def create_remediation_pull_request(self, repository_id, base_branch, branch_name, title, body):
        self.calls.append(("pr", base_branch, branch_name, body))
        return {"number": 42, "html_url": "https://ghes.example/pr/42"}

    def get_remediation_pull_request(self, repository_id, pr_number):
        return {"state": self.state, "merged": self.merged, "head_sha": self.head, "body": self.pr_body}

    def get_required_checks(self, repository_id, head_sha, names):
        self.calls.append(("checks", head_sha, names))
        return {name: self.checks.get(name, "missing") for name in names}

    def merge_remediation_pull_request(self, repository_id, pr_number, head_sha):
        self.calls.append(("merge", pr_number, head_sha))
        return self.confirm_merge


@pytest.fixture
def context(migrated_database):
    engine = create_engine(migrated_database)
    # Each test gets fresh workspace/user/repository/job rows with uuid4 identifiers,
    # so only remediation runs need explicit cleanup before the assertions run.
    with engine.begin() as connection:
        connection.execute(delete(domain.remediation_runs))
    workspace, user, enterprise, repository, job = [str(uuid4()) for _ in range(5)]
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(id=workspace, slug=f"rem-{workspace[:8]}", name="Remediation", created_at=now, updated_at=now))
        connection.execute(insert(domain.users).values(id=user, email=f"{workspace}@example.com", display_name="Remediation", created_at=now, updated_at=now))
        connection.execute(insert(domain.github_enterprise_instances).values(id=enterprise, host=f"{workspace.replace('-', '')}.ghes.example", display_name="GHES", created_at=now, updated_at=now))
        connection.execute(insert(domain.repositories).values(
            id=repository, workspace_id=workspace, enterprise_instance_id=enterprise,
            github_repo_id=1, owner="example", name="repo", full_name="example/repo",
            default_branch="main", access_mode="read_only", created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.review_jobs).values(
            id=job, workspace_id=workspace, repository_id=repository, pr_number=7,
            base_branch="main", head_sha="c" * 40, mode="standard", source="api",
            status="completed", review_status="awaiting_review", synthesis_status="succeeded",
            automation_created=True, request_snapshot={}, config_snapshot={},
            queued_at=now, finished_at=now, created_at=now, updated_at=now,
        ))
        connection.execute(insert(domain.findings).values(
            id=uuid4(), job_id=job, source_type="manual", evidence=[], severity="p1",
            issue_type="correctness", fingerprint="f", title="Fix", path="src/a.py", line=1,
            side="right", body="Broken", suggestion="Fix it", status="pending", translations={},
            created_at=now, updated_at=now,
        ))
    github = FakeGitHub()
    service = RemediationService(engine, github)
    yield service, github, engine, job, repository, user
    engine.dispose()


def start(context):
    service, _, _, job, _, user = context
    return service.start(job, user, ["ci"])


def test_start_snapshots_platform_findings_and_is_idempotent(context):
    service, github, _, _, _, _ = context
    run = start(context)
    assert run["round_count"] == 1
    assert run["findings_snapshot"][0]["title"] == "Fix"
    assert run["required_checks"] == ["ci"]
    assert service.start(run["job_id"], run["actor_user_id"], ["ci"])["id"] == run["id"]
    assert github.calls == []


def test_human_pr_cannot_start_remediation(context):
    service, github, engine, job, _, user = context
    with engine.begin() as connection:
        connection.execute(update(domain.review_jobs).where(domain.review_jobs.c.id == job).values(automation_created=False))
    with pytest.raises(RemediationError) as caught:
        start(context)
    assert caught.value.code == "remediation.not_automation_created"
    assert github.calls == []


def test_claim_is_atomic_and_lease_is_owned(context):
    service, _, _, _, _, _ = context
    run = start(context)
    assert service.claim("worker-a")["id"] == run["id"]
    assert service.claim("worker-b") is None
    with pytest.raises(RemediationError) as caught:
        service.complete(run["id"], "worker-b", {"src/a.py": "fixed"}, "Fixed")
    assert caught.value.code == "remediation.lease_invalid"
    service.heartbeat(run["id"], "worker-a")


def test_complete_publishes_branch_commit_and_marked_pr(context):
    service, github, _, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    done = service.complete(run["id"], "worker-a", {"src/a.py": "fixed"}, "Fixed")
    assert done["status"] == "awaiting_review"
    assert done["pr_number"] == 42
    assert github.calls[0][0] == "branch"
    assert github.calls[1][2] == {"src/a.py": "fixed"}
    assert github.calls[2][0] == "pr"
    assert "<!-- nexa:remediation -->" in github.calls[2][3]


@pytest.mark.parametrize("path", ["../escape", "/absolute", ".git/config", "a/../../b"])
def test_complete_rejects_unsafe_paths_before_github(context, path):
    service, github, _, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    with pytest.raises(RemediationError) as caught:
        service.complete(run["id"], "worker-a", {path: "bad"}, "Bad")
    assert caught.value.code == "remediation.path_invalid"
    assert github.calls == []


def review_job(context, head, *, automation=True, finding=False):
    """Insert the Review Job GitHub would create for the remediation PR.

    The remediation run's PR number is the one returned by FakeGitHub (42), not the
    source PR number, so record_review()'s PR-identity check can match it.
    """
    _, github, engine, job, repository, user = context
    review_id = str(uuid4())
    now = datetime.now(timezone.utc)
    with engine.begin() as connection:
        source = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == job)).mappings().one()
        connection.execute(insert(domain.review_jobs).values(
            id=review_id, workspace_id=source["workspace_id"], repository_id=repository,
            pr_number=42, base_branch="main", head_sha=head, mode="standard",
            source="api", status="completed", review_status="awaiting_review",
            synthesis_status="succeeded", automation_created=automation,
            request_snapshot={}, config_snapshot={}, queued_at=now, finished_at=now,
            created_at=now, updated_at=now,
        ))
        if finding:
            connection.execute(insert(domain.findings).values(
                id=uuid4(), job_id=review_id, source_type="manual", evidence=[], severity="p1",
                issue_type="correctness", fingerprint="next", title="Still broken", path="src/a.py",
                line=2, side="right", body="Still broken", suggestion="Fix again", status="pending", translations={},
                created_at=now, updated_at=now,
            ))
    return review_id


def test_second_round_uses_new_platform_findings(context):
    service, _, _, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    done = service.complete(run["id"], "worker-a", {"src/a.py": "fixed"}, "Fixed")
    review = review_job(context, done["head_sha"], finding=True)
    second = service.record_review(run["id"], review)
    assert second["status"] == "queued" and second["round_count"] == 2
    assert second["findings_snapshot"][0]["title"] == "Still broken"
    claimed = service.claim("worker-a")
    final = service.complete(claimed["id"], "worker-a", {"src/a.py": "fixed again"}, "Fixed again")
    review = review_job(context, final["head_sha"], finding=True)
    blocked = service.record_review(run["id"], review)
    assert blocked["status"] == "blocked" and blocked["round_count"] == 2
    assert blocked["error"] == "remediation.round_limit"


def test_merge_requires_exact_head_required_checks_and_marker(context):
    service, github, _, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    done = service.complete(run["id"], "worker-a", {"src/a.py": "fixed"}, "Fixed")
    review = review_job(context, done["head_sha"])
    assert service.record_review(run["id"], review)["status"] == "awaiting_checks"
    github.pr_body = "human wrote this"
    with pytest.raises(RemediationError) as caught:
        service.try_merge(run["id"])
    assert caught.value.code == "remediation.pr_not_automation_created"
    assert not any(call[0] == "merge" for call in github.calls)
    github.pr_body = "<!-- nexa:remediation -->"
    github.head = "d" * 40
    with pytest.raises(RemediationError):
        service.try_merge(run["id"])
    assert not any(call[0] == "merge" for call in github.calls)
    github.head = done["head_sha"]
    github.checks = {"ci": "failure"}
    assert service.try_merge(run["id"])["status"] == "blocked"


def test_successful_merge_is_audited(context):
    service, github, engine, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    done = service.complete(run["id"], "worker-a", {"src/a.py": "fixed"}, "Fixed")
    review = review_job(context, done["head_sha"])
    service.record_review(run["id"], review)
    merged = service.try_merge(run["id"])
    assert merged["status"] == "merged" and merged["merged_at"]
    assert github.calls[-1] == ("merge", 42, done["head_sha"])
    with engine.connect() as connection:
        actions = connection.execute(__import__("sqlalchemy").select(domain.audit_events.c.action).where(domain.audit_events.c.target_id == run["id"])).scalars().all()
    assert "remediation.merged" in actions


def test_unconfirmed_merge_fails_closed(context):
    service, github, _, _, _, _ = context
    start(context)
    run = service.claim("worker-a")
    done = service.complete(run["id"], "worker-a", {"src/a.py": "fixed"}, "Fixed")
    review = review_job(context, done["head_sha"])
    service.record_review(run["id"], review)
    github.confirm_merge = False
    with pytest.raises(RemediationError):
        service.try_merge(run["id"])
    assert service.get(run["id"])["status"] == "failed"

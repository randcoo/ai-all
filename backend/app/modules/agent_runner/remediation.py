from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.db import schema as domain
from app.modules.agent_runner.publication_contracts import PublicationError


ACTIONABLE = {"pending", "approved", "changes_requested"}
_MAX_FILES = 100
_MAX_FILE_BYTES = 1_000_000
_MAX_TOTAL_BYTES = 5_000_000


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (UUID, str)):
        return str(value)
    return value


def _advisory_key(value: str) -> tuple[int, int]:
    identifier = UUID(value)
    raw = identifier.bytes
    return tuple(
        value if value < 2**31 else value - 2**32
        for value in (int.from_bytes(raw[:4], "big"), int.from_bytes(raw[4:8], "big"))
    )


class RemediationError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}", "title": "Remediation error",
            "status": self.status, "code": self.code, "detail": self.detail,
        }


class RemediationService:
    def __init__(self, engine: Engine, github: Any) -> None:
        self.engine = engine
        self.github = github

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    @contextmanager
    def _guard(self, run_id: str):
        first, second = _advisory_key(run_id)
        connection = self.engine.connect()
        try:
            connection.execute(
                text("SELECT pg_advisory_lock(CAST(:first AS integer), CAST(:second AS integer))"),
                {"first": first, "second": second},
            )
            connection.commit()
            yield
        finally:
            connection.rollback()
            connection.execute(
                text("SELECT pg_advisory_unlock(CAST(:first AS integer), CAST(:second AS integer))"),
                {"first": first, "second": second},
            )
            connection.commit()
            connection.close()

    def _audit(self, connection, run: dict, action: str, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=run["workspace_id"], actor_type="service",
            auth_method="api_key", request_id=str(uuid4()), action=action,
            target_type="remediation_run", target_id=run["id"],
            metadata={"job_id": str(run["job_id"]), "round": run["round_count"], **(metadata or {})},
        ))

    @staticmethod
    def _finding_snapshot(rows) -> list[dict]:
        fields = ("id", "version", "severity", "issue_type", "title", "path", "line", "side", "body", "suggestion", "status")
        return [{field: _jsonable(row[field]) for field in fields} for row in rows]

    def _actionable(self, connection, job_id) -> list[dict]:
        rows = connection.execute(
            select(domain.findings).where(
                domain.findings.c.job_id == job_id,
                domain.findings.c.status.in_(ACTIONABLE),
            ).order_by(domain.findings.c.created_at, domain.findings.c.id)
        ).mappings().all()
        return self._finding_snapshot(rows)

    def start(self, job_id: str, actor: str, required_checks: list[str]) -> dict:
        if not required_checks or len(required_checks) > 20 or any(not name.strip() or len(name) > 200 for name in required_checks):
            raise RemediationError(400, "remediation.checks_invalid", "Provide between 1 and 20 non-empty required check names")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                job = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == job_id).with_for_update()).mappings().first()
                if job is None:
                    raise RemediationError(404, "remediation.job_not_found", "Review Job not found")
                if not job["automation_created"]:
                    raise RemediationError(409, "remediation.not_automation_created", "Only automation-created PRs are eligible")
                if job["status"] != "completed":
                    raise RemediationError(409, "remediation.job_not_completed", "Review Job must be completed")
                existing = connection.execute(select(domain.remediation_runs).where(domain.remediation_runs.c.job_id == job_id)).mappings().first()
                if existing is not None:
                    return _jsonable(dict(existing))
                findings = self._actionable(connection, job_id)
                if not findings:
                    raise RemediationError(409, "remediation.no_findings", "Job has no actionable Final Findings")
                run_id = uuid4()
                connection.execute(insert(domain.remediation_runs).values(
                    id=run_id, workspace_id=job["workspace_id"], job_id=job_id,
                    actor_user_id=actor, max_rounds=2, round_count=1, status="queued",
                    findings_snapshot=findings, base_branch=job["base_branch"],
                    source_head_sha=job["head_sha"], required_checks=list(dict.fromkeys(required_checks)),
                    created_at=now, updated_at=now,
                ))
                run = connection.execute(select(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id)).mappings().one()
                self._audit(connection, run, "remediation.started", {"finding_ids": [finding["id"] for finding in findings]})
                return _jsonable(dict(run))
        except IntegrityError as exc:
            raise RemediationError(409, "remediation.already_exists", "Remediation already exists for this Job") from exc

    def get(self, run_id: str) -> dict:
        with self.engine.connect() as connection:
            run = connection.execute(select(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id)).mappings().first()
        if run is None:
            raise RemediationError(404, "remediation.not_found", "Remediation run not found")
        return _jsonable(dict(run))

    def list_for_job(self, job_id: str) -> list[dict]:
        with self.engine.connect() as connection:
            rows = connection.execute(select(domain.remediation_runs).where(domain.remediation_runs.c.job_id == job_id)).mappings().all()
        return _jsonable([dict(row) for row in rows])

    def claim(self, worker_name: str) -> dict | None:
        if not worker_name or len(worker_name) > 200:
            raise RemediationError(400, "remediation.worker_invalid", "Worker name is invalid")
        now = self._now()
        with self.engine.begin() as connection:
            row = connection.execute(
                select(domain.remediation_runs).where(
                    domain.remediation_runs.c.status == "queued",
                ).order_by(domain.remediation_runs.c.created_at).with_for_update(skip_locked=True).limit(1)
            ).mappings().first()
            if row is None:
                row = connection.execute(
                    select(domain.remediation_runs).where(
                        domain.remediation_runs.c.status == "running",
                        domain.remediation_runs.c.lease_expires_at < now,
                    ).order_by(domain.remediation_runs.c.created_at).with_for_update(skip_locked=True).limit(1)
                ).mappings().first()
            if row is None:
                return None
            values = {"status": "running", "worker_name": worker_name, "lease_expires_at": now + timedelta(minutes=2), "updated_at": now}
            connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == row["id"]).values(**values))
            self._audit(connection, {**row, **values}, "remediation.claimed", {"worker_name": worker_name})
            return self.get(row["id"])

    def heartbeat(self, run_id: str, worker_name: str) -> dict:
        now = self._now()
        with self.engine.begin() as connection:
            result = connection.execute(update(domain.remediation_runs).where(
                domain.remediation_runs.c.id == run_id,
                domain.remediation_runs.c.status == "running",
                domain.remediation_runs.c.worker_name == worker_name,
                domain.remediation_runs.c.lease_expires_at >= now,
            ).values(lease_expires_at=now + timedelta(minutes=2), updated_at=now))
            if result.rowcount != 1:
                raise RemediationError(409, "remediation.lease_invalid", "Remediation lease is not owned by this Worker")
        return self.get(run_id)

    @staticmethod
    def _validate_files(files: dict[str, str]) -> None:
        if not files or len(files) > _MAX_FILES:
            raise RemediationError(400, "remediation.files_invalid", "Provide between 1 and 100 changed text files")
        total = 0
        for path, content in files.items():
            pure = PurePosixPath(path)
            if not path or pure.is_absolute() or ".." in pure.parts or ".git" in pure.parts or str(pure) != path or path.startswith("/"):
                raise RemediationError(400, "remediation.path_invalid", "Changed file path is invalid")
            if not isinstance(content, str):
                raise RemediationError(400, "remediation.files_invalid", "Only UTF-8 text files are supported")
            size = len(content.encode("utf-8"))
            total += size
            if size > _MAX_FILE_BYTES or total > _MAX_TOTAL_BYTES:
                raise RemediationError(413, "remediation.files_too_large", "Changed files exceed the remediation size limit")

    def complete(self, run_id: str, worker_name: str, files: dict[str, str], summary: str) -> dict:
        self._validate_files(files)
        if not summary.strip() or len(summary) > 4000:
            raise RemediationError(400, "remediation.summary_invalid", "Summary is required and limited to 4000 characters")
        with self._guard(run_id):
            run = self.get(run_id)
            now = self._now()
            if run["status"] != "running" or run["worker_name"] != worker_name:
                raise RemediationError(409, "remediation.lease_invalid", "Remediation is not owned by this Worker")
            if run["lease_expires_at"] and datetime.fromisoformat(run["lease_expires_at"]) < now:
                raise RemediationError(409, "remediation.lease_expired", "Remediation lease has expired")
            job = run["job_id"]
            with self.engine.connect() as connection:
                source_job = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == job)).mappings().one()
            branch = f"nexa/remediation/{run_id}"
            try:
                if run["round_count"] == 1:
                    self.github.create_branch(source_job["repository_id"], branch, run["source_head_sha"])
                parent = run["head_sha"] or run["source_head_sha"]
                head = self.github.create_remediation_commit(
                    source_job["repository_id"], branch, parent, files,
                    f"fix: address Nexa findings (round {run['round_count']})",
                )
                pr = run
                if run["round_count"] == 1:
                    created = self.github.create_remediation_pull_request(
                        source_job["repository_id"], run["base_branch"], branch,
                        f"fix: address Nexa findings for PR #{source_job['pr_number']}",
                        f"<!-- nexa:remediation -->\n\nAutomated remediation of Nexa Final Findings.\n\n{summary}",
                    )
                    pr = {**run, "pr_number": created["number"], "pr_url": created["html_url"]}
                values = {"status": "awaiting_review", "head_sha": head, "branch_name": branch, "worker_name": None, "lease_expires_at": None, "updated_at": now}
                if run["round_count"] == 1:
                    # Persist the PR identity so later review rounds and merges can
                    # verify that a Review Job belongs to *this* remediation PR.
                    values.update(pr_number=created["number"], pr_url=created["html_url"])
                with self.engine.begin() as connection:
                    connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(**values))
                    self._audit(connection, {**pr, **values}, "remediation.round_completed", {"head_sha": head})
            except Exception as exc:
                code = getattr(exc, "code", "remediation.github_failed")
                with self.engine.begin() as connection:
                    connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(status="failed", error=code, worker_name=None, lease_expires_at=None, updated_at=now))
                    self._audit(connection, run, "remediation.failed", {"error_code": code})
                raise
            return self.get(run_id)

    def record_review(self, run_id: str, review_job_id: str) -> dict:
        with self._guard(run_id):
            run = self.get(run_id)
            if run["status"] != "awaiting_review":
                raise RemediationError(409, "remediation.review_not_expected", "Remediation is not awaiting a review")
            with self.engine.connect() as connection:
                source = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == run["job_id"])).mappings().one()
                review = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == review_job_id)).mappings().first()
                if review is None or review["id"] == source["id"]:
                    raise RemediationError(404, "remediation.review_not_found", "Remediation Review Job not found")
                if not review["automation_created"] or review["repository_id"] != source["repository_id"] or review["pr_number"] != run["pr_number"]:
                    raise RemediationError(409, "remediation.review_mismatch", "Review Job does not belong to this remediation PR")
                if review["head_sha"] != run["head_sha"] or review["status"] != "completed":
                    raise RemediationError(409, "remediation.review_head_mismatch", "Review must be completed for the exact remediation Head")
                findings = self._actionable(connection, review_job_id)
                values = {"updated_at": self._now()}
                if findings and run["round_count"] < run["max_rounds"]:
                    values.update(status="queued", round_count=run["round_count"] + 1, findings_snapshot=findings)
                    action = "remediation.next_round"
                elif findings:
                    values.update(status="blocked", error="remediation.round_limit")
                    action = "remediation.blocked"
                else:
                    values.update(status="awaiting_checks", findings_snapshot=[])
                    action = "remediation.review_passed"
                with self.engine.begin() as connection:
                    connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(**values))
                    self._audit(connection, {**run, **values}, action, {"review_job_id": review_job_id, "finding_ids": [finding["id"] for finding in findings]})
            return self.get(run_id)

    def try_merge(self, run_id: str) -> dict:
        with self._guard(run_id):
            run = self.get(run_id)
            if run["status"] != "awaiting_checks":
                raise RemediationError(409, "remediation.not_ready", "Remediation is not ready to merge")
            with self.engine.connect() as connection:
                job = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == run["job_id"])).mappings().one()
            try:
                pr = self.github.get_remediation_pull_request(job["repository_id"], run["pr_number"])
                if pr["state"] != "open" or pr["merged"] or pr["head_sha"] != run["head_sha"]:
                    raise RemediationError(409, "remediation.pr_changed", "Remediation PR is closed, merged, or has a different Head")
                body = pr.get("body")
                if not isinstance(body, str) or "<!-- nexa:remediation -->" not in body:
                    raise RemediationError(409, "remediation.pr_not_automation_created", "Pull request lacks the Nexa remediation marker")
                checks = self.github.get_required_checks(job["repository_id"], run["head_sha"], run["required_checks"])
                if any(state != "success" for state in checks.values()):
                    with self.engine.begin() as connection:
                        connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(status="blocked", error="remediation.checks_failed", updated_at=self._now()))
                        self._audit(connection, run, "remediation.blocked", {"checks": checks})
                    return self.get(run_id)
                if not self.github.merge_remediation_pull_request(job["repository_id"], run["pr_number"], run["head_sha"]):
                    raise RemediationError(409, "remediation.merge_rejected", "GitHub did not confirm the merge")
            except RemediationError as exc:
                # A rejected merge or a GitHub failure leaves the PR in an unknown
                # state; fail closed so a human must investigate instead of retrying.
                if exc.code in {"remediation.merge_rejected", "remediation.github_failed"}:
                    with self.engine.begin() as connection:
                        connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(status="failed", error=exc.code, updated_at=self._now()))
                        self._audit(connection, run, "remediation.failed", {"error_code": exc.code})
                raise
            except Exception as exc:
                code = getattr(exc, "code", "remediation.github_failed")
                with self.engine.begin() as connection:
                    connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(status="failed", error=code, updated_at=self._now()))
                    self._audit(connection, run, "remediation.failed", {"error_code": code})
                raise
            now = self._now()
            with self.engine.begin() as connection:
                connection.execute(update(domain.remediation_runs).where(domain.remediation_runs.c.id == run_id).values(status="merged", merged_at=now, updated_at=now))
                self._audit(connection, {**run, "status": "merged"}, "remediation.merged")
            return self.get(run_id)

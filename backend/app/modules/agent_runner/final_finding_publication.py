from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.final_findings import FinalFindingService
from app.modules.agent_runner.github import (
    build_request_changes_body,
    build_self_authored_review_body,
)
from app.modules.agent_runner.publication_contracts import (
    PublicationError,
    PublicationLanguage,
    final_finding_publication_marker,
    render_final_finding_comment,
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    return value


_PUBLICATION_LOCK_NAMESPACE = 0x4E455841


def _advisory_key(value: str) -> tuple[int, int]:
    identifier = UUID(value)
    values = (
        int.from_bytes(identifier.bytes[:4], "big"),
        int.from_bytes(identifier.bytes[4:8], "big"),
    )
    return tuple(value if value < 2**31 else value - 2**32 for value in values)


class FinalFindingPublicationService:
    def __init__(
        self,
        engine: Engine,
        github_adapter: Any,
        final_findings: FinalFindingService | None = None,
    ) -> None:
        self.engine = engine
        self.github = github_adapter
        self.findings = final_findings or FinalFindingService(engine)

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    @contextmanager
    def _finding_guard(self, finding_id: str):
        _, key = _advisory_key(finding_id)
        connection = self.engine.connect()
        try:
            connection.execute(
                text("SELECT pg_advisory_lock(CAST(:namespace AS integer), CAST(:key AS integer))"),
                {"namespace": _PUBLICATION_LOCK_NAMESPACE, "key": key},
            )
            connection.commit()
            yield
        finally:
            try:
                connection.rollback()
                connection.execute(
                    text("SELECT pg_advisory_unlock(CAST(:namespace AS integer), CAST(:key AS integer))"),
                    {"namespace": _PUBLICATION_LOCK_NAMESPACE, "key": key},
                )
                connection.commit()
            finally:
                connection.close()

    @contextmanager
    def _job_guard(self, job_id: str):
        _, key = _advisory_key(job_id)
        namespace = _PUBLICATION_LOCK_NAMESPACE + 1
        connection = self.engine.connect()
        try:
            connection.execute(
                text("SELECT pg_advisory_lock(CAST(:namespace AS integer), CAST(:key AS integer))"),
                {"namespace": namespace, "key": key},
            )
            connection.commit()
            yield
        finally:
            try:
                connection.rollback()
                connection.execute(
                    text("SELECT pg_advisory_unlock(CAST(:namespace AS integer), CAST(:key AS integer))"),
                    {"namespace": namespace, "key": key},
                )
                connection.commit()
            finally:
                connection.close()

    @staticmethod
    def _try_finding_lock(connection, finding_id: str) -> bool:
        _, key = _advisory_key(finding_id)
        return bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(CAST(:namespace AS integer), CAST(:key AS integer))"),
                {"namespace": _PUBLICATION_LOCK_NAMESPACE, "key": key},
            ).scalar_one()
        )

    @staticmethod
    def _unlock_finding(connection, finding_id: str) -> None:
        _, key = _advisory_key(finding_id)
        connection.execute(
            text("SELECT pg_advisory_unlock(CAST(:namespace AS integer), CAST(:key AS integer))"),
            {"namespace": _PUBLICATION_LOCK_NAMESPACE, "key": key},
        )

    @staticmethod
    def _language(language: str) -> PublicationLanguage:
        if language not in {"en", "zh", "ko"}:
            raise PublicationError(400, "publication.language_invalid", "language must be en, zh, or ko")
        return language

    def _audit(
        self,
        connection,
        actor: str | None,
        action: str,
        finding_id: str,
        workspace_id,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(),
            workspace_id=workspace_id,
            actor_type="service" if actor is None else "user",
            actor_user_id=actor,
            auth_method="worker_recovery" if actor is None else "api_key",
            request_id=str(uuid4()),
            action=action,
            target_type="finding",
            target_id=finding_id,
            metadata={"actor": actor, **(metadata or {})} if actor else (metadata or {}),
        ))

    def _claim(self, finding_id: str, actor: str, language: PublicationLanguage, *, allow_failed: bool = False) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                finding = connection.execute(
                    select(domain.findings).where(domain.findings.c.id == finding_id).with_for_update()
                ).mappings().first()
                if finding is None:
                    raise PublicationError(404, "publication.finding_not_found", "Final Finding not found")
                if finding["status"] == "published":
                    latest = connection.execute(
                        select(domain.finding_publication_attempts)
                        .where(
                            domain.finding_publication_attempts.c.finding_id == finding_id,
                            domain.finding_publication_attempts.c.status == "succeeded",
                        )
                        .order_by(domain.finding_publication_attempts.c.attempt_number.desc())
                        .limit(1)
                    ).mappings().first()
                    return {
                        "id": finding_id,
                        "status": "published",
                        "language": latest["language"] if latest else language,
                        "github_comment_id": finding["github_comment_id"],
                        "github_comment_url": finding["github_comment_url"],
                        "already_published": True,
                    }
                if finding["status"] != "approved" and not (allow_failed and finding["status"] == "failed"):
                    raise PublicationError(409, "publication.not_approved", "Only approved Findings can be published; failed Findings require explicit retry")
                job = connection.execute(
                    select(domain.review_jobs).where(domain.review_jobs.c.id == finding["job_id"])
                ).mappings().one()
                if job["status"] != "completed":
                    raise PublicationError(409, "publication.job_not_completed", "Review Job must be completed before publication")
                repository = connection.execute(
                    select(domain.repositories).where(domain.repositories.c.id == job["repository_id"])
                ).mappings().one()
                translations = finding["translations"] or {}
                if language != "en" and language not in translations:
                    raise PublicationError(409, "publication.translation_missing", f"{language} translation is not available")
                attempt_number = connection.execute(
                    select(func.coalesce(func.max(domain.finding_publication_attempts.c.attempt_number), 0) + 1)
                    .where(domain.finding_publication_attempts.c.finding_id == finding_id)
                ).scalar_one()
                marker = final_finding_publication_marker(finding_id, job["head_sha"], language)
                metadata = {
                    "actor": actor,
                    "job_id": str(job["id"]),
                    "repository_id": str(repository["id"]),
                    "pr_number": job["pr_number"],
                    "head_sha": job["head_sha"],
                    "marker": marker,
                }
                attempt_id = uuid4()
                connection.execute(insert(domain.finding_publication_attempts).values(
                    id=attempt_id,
                    finding_id=finding_id,
                    attempt_number=attempt_number,
                    status="running",
                    language=language,
                    metadata=metadata,
                    started_at=now,
                    created_at=now,
                ))
                connection.execute(update(domain.findings).where(domain.findings.c.id == finding_id).values(
                    status="publishing",
                    version=finding["version"] + 1,
                    publish_error=None,
                    updated_at=now,
                ))
                self._audit(connection, actor, "final_finding.publication_claimed", finding_id, job["workspace_id"], {
                    "attempt_number": attempt_number,
                    "attempt_id": str(attempt_id),
                    "language": language,
                    "job_id": str(job["id"]),
                    "head_sha": job["head_sha"],
                })
                return {
                    "finding": dict(finding),
                    "job": dict(job),
                    "repository": dict(repository),
                    "attempt_number": attempt_number,
                    "attempt_id": str(attempt_id),
                    "language": language,
                    "marker": marker,
                }
        except PublicationError:
            raise
        except IntegrityError as exc:
            raise PublicationError(409, "publication.claim_conflict", "Final Finding publication claim conflicts") from exc
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc

    def _finish(
        self,
        claim: dict[str, Any],
        actor: str,
        *,
        error: PublicationError | None = None,
        comment: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = self._now()
        finding_id = str(claim["finding"]["id"])
        job = claim["job"]
        try:
            with self.engine.begin() as connection:
                attempt = connection.execute(
                    select(domain.finding_publication_attempts).where(
                        domain.finding_publication_attempts.c.finding_id == finding_id,
                        domain.finding_publication_attempts.c.attempt_number == claim["attempt_number"],
                    ).with_for_update()
                ).mappings().one()
                if attempt["status"] != "running":
                    raise PublicationError(409, "publication.attempt_not_running", "Publication Attempt is not running")
                if error is None:
                    connection.execute(update(domain.finding_publication_attempts).where(
                        domain.finding_publication_attempts.c.finding_id == finding_id,
                        domain.finding_publication_attempts.c.attempt_number == claim["attempt_number"],
                    ).values(
                        status="succeeded",
                        github_comment_id=comment["id"],
                        github_comment_url=comment["html_url"],
                        finished_at=now,
                    ))
                    connection.execute(update(domain.findings).where(domain.findings.c.id == finding_id).values(
                        status="published",
                        version=claim["finding"]["version"] + 2,
                        github_comment_id=comment["id"],
                        github_comment_url=comment["html_url"],
                        publish_error=None,
                        updated_at=now,
                    ))
                    action = "final_finding.published"
                else:
                    connection.execute(update(domain.finding_publication_attempts).where(
                        domain.finding_publication_attempts.c.finding_id == finding_id,
                        domain.finding_publication_attempts.c.attempt_number == claim["attempt_number"],
                    ).values(status="failed", error=error.code, finished_at=now))
                    connection.execute(update(domain.findings).where(domain.findings.c.id == finding_id).values(
                        status="failed",
                        version=claim["finding"]["version"] + 2,
                        publish_error=error.code,
                        updated_at=now,
                    ))
                    action = "final_finding.publication_failed"
                self._refresh_job(connection, job["id"], now)
                self._audit(connection, actor, action, finding_id, job["workspace_id"], {
                    "attempt_number": claim["attempt_number"],
                    "attempt_id": claim["attempt_id"],
                    "language": claim["language"],
                    "job_id": str(job["id"]),
                    "github_comment_id": comment["id"] if comment else None,
                    "github_comment_url": comment["html_url"] if comment else None,
                    "error_code": error.code if error else None,
                })
        except PublicationError:
            raise
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication result could not be stored") from exc
        if error is not None:
            raise error
        return {
            "id": finding_id,
            "status": "published",
            "language": claim["language"],
            "github_comment_id": comment["id"],
            "github_comment_url": comment["html_url"],
            "attempt_number": claim["attempt_number"],
            "already_published": False,
        }

    def _refresh_job(self, connection, job_id, now: datetime) -> None:
        statuses = list(connection.execute(
            select(domain.findings.c.status).where(domain.findings.c.job_id == job_id)
        ).scalars())
        if "failed" in statuses:
            review_status = "partial_failed"
        elif statuses and all(status == "published" for status in statuses):
            review_status = "published"
        elif "pending" in statuses:
            review_status = "awaiting_review"
        elif "changes_requested" in statuses:
            review_status = "changes_requested"
        else:
            review_status = "approved"
        connection.execute(update(domain.review_jobs).where(domain.review_jobs.c.id == job_id).values(
            review_status=review_status,
            updated_at=now,
        ))

    def publish(
        self,
        finding_id: str,
        actor: str,
        language: PublicationLanguage = "en",
        *,
        _retry: bool = False,
    ) -> dict[str, Any]:
        with self._finding_guard(finding_id):
            return self._publish_locked(finding_id, actor, language, _retry=_retry)

    def _publish_locked(
        self,
        finding_id: str,
        actor: str,
        language: PublicationLanguage = "en",
        *,
        _retry: bool = False,
    ) -> dict[str, Any]:
        language = self._language(language)
        claim = self._claim(finding_id, actor, language, allow_failed=_retry)
        if claim.get("already_published"):
            return claim
        repository_id = str(claim["repository"]["id"])
        pr_number = claim["job"]["pr_number"]
        try:
            pull_request = self.github.get_pull_request(repository_id, pr_number)
            if pull_request["head_sha"] != claim["job"]["head_sha"]:
                raise PublicationError(409, "publication.head_mismatch", "Live PR Head does not match the Review Job")
            existing = self.github.find_comment_by_marker(repository_id, pr_number, claim["marker"])
            if existing is not None:
                return self._finish(claim, actor, comment=existing)
            body = render_final_finding_comment(claim["finding"], claim["job"]["head_sha"], language)
            comment = self.github.create_inline_comment(
                repository_id,
                pr_number,
                claim["job"]["head_sha"],
                claim["finding"]["path"],
                claim["finding"]["line"],
                claim["finding"]["side"].upper(),
                body,
            )
            return self._finish(claim, actor, comment=comment)
        except PublicationError as exc:
            self._finish(claim, actor, error=exc)
            raise
        except Exception as exc:
            error = PublicationError(502, "publication.github_failed", "GitHub publication failed", transient=True)
            self._finish(claim, actor, error=error)
            raise error from exc

    def approve_and_publish(
        self,
        finding_id: str,
        actor: str,
        language: PublicationLanguage = "en",
    ) -> dict[str, Any]:
        current = self.findings.get(finding_id)
        if current["status"] not in {"approved", "failed", "published"}:
            self.findings.decide(finding_id, actor, "approved", None, current["etag"])
        return self.publish(finding_id, actor, language)

    def _require_job(self, job_id: str) -> None:
        try:
            with self.engine.connect() as connection:
                if connection.execute(select(domain.review_jobs.c.id).where(domain.review_jobs.c.id == job_id)).first() is None:
                    raise PublicationError(404, "publication.job_not_found", "Review Job not found")
        except PublicationError:
            raise
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc

    def publish_batch(
        self,
        job_id: str,
        actor: str,
        language: PublicationLanguage = "en",
    ) -> dict[str, Any]:
        language = self._language(language)
        self._require_job(job_id)
        with self.engine.connect() as connection:
            finding_ids = list(connection.execute(
                select(domain.findings.c.id).where(
                    domain.findings.c.job_id == job_id,
                    domain.findings.c.status == "approved",
                ).order_by(domain.findings.c.created_at, domain.findings.c.id)
            ).scalars())
        results = []
        for finding_id in finding_ids:
            try:
                results.append(self.publish(str(finding_id), actor, language))
            except PublicationError as exc:
                results.append({"id": str(finding_id), "status": "failed", "error_code": exc.code})
        return {
            "claimed": len(finding_ids),
            "published": sum(result["status"] == "published" for result in results),
            "failed": sum(result["status"] == "failed" for result in results),
            "results": results,
        }

    def retry_failed(
        self,
        job_id: str,
        actor: str,
        language: PublicationLanguage = "en",
    ) -> dict[str, Any]:
        language = self._language(language)
        self._require_job(job_id)
        with self.engine.connect() as connection:
            finding_ids = list(connection.execute(
                select(domain.findings.c.id).where(
                    domain.findings.c.job_id == job_id,
                    domain.findings.c.status == "failed",
                ).order_by(domain.findings.c.created_at, domain.findings.c.id)
            ).scalars())
        results = []
        for finding_id in finding_ids:
            try:
                results.append(self.publish(str(finding_id), actor, language, _retry=True))
            except PublicationError as exc:
                results.append({"id": str(finding_id), "status": "failed", "error_code": exc.code})
        return {"retried": len(finding_ids), "results": results}

    def recover_stale(self, actor: str | None, *, older_than_seconds: int = 900) -> dict[str, Any]:
        try:
            return self._recover_stale(actor, older_than_seconds=older_than_seconds)
        except PublicationError:
            raise
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc

    def _recover_stale(self, actor: str | None, *, older_than_seconds: int = 900) -> dict[str, Any]:
        if older_than_seconds <= 0:
            raise PublicationError(400, "publication.recovery_window_invalid", "Recovery window must be positive")
        now = self._now()
        cutoff = now - timedelta(seconds=older_than_seconds)
        recovered = 0
        with self.engine.begin() as connection:
            rows = connection.execute(
                select(
                    domain.finding_publication_attempts.c.finding_id,
                    domain.finding_publication_attempts.c.attempt_number,
                    domain.findings.c.job_id,
                    domain.review_jobs.c.workspace_id,
                )
                .select_from(domain.finding_publication_attempts)
                .join(domain.findings, domain.findings.c.id == domain.finding_publication_attempts.c.finding_id)
                .join(domain.review_jobs, domain.review_jobs.c.id == domain.findings.c.job_id)
                .where(
                    domain.finding_publication_attempts.c.status == "running",
                    domain.finding_publication_attempts.c.started_at < cutoff,
                    domain.findings.c.status == "publishing",
                )
            ).mappings().all()
            for row in rows:
                if not self._try_finding_lock(connection, str(row["finding_id"])):
                    continue
                try:
                    finding = connection.execute(
                        select(domain.findings).where(domain.findings.c.id == row["finding_id"]).with_for_update()
                    ).mappings().one()
                    if finding["status"] != "publishing":
                        continue
                    connection.execute(update(domain.finding_publication_attempts).where(
                        domain.finding_publication_attempts.c.finding_id == row["finding_id"],
                        domain.finding_publication_attempts.c.attempt_number == row["attempt_number"],
                    ).values(
                        status="failed",
                        error="publication.interrupted",
                        finished_at=now,
                    ))
                    connection.execute(update(domain.findings).where(domain.findings.c.id == row["finding_id"]).values(
                        status="failed",
                        version=finding["version"] + 1,
                        publish_error="publication.interrupted",
                        updated_at=now,
                    ))
                    self._refresh_job(connection, row["job_id"], now)
                    self._audit(connection, actor, "final_finding.publication_recovered", str(row["finding_id"]), row["workspace_id"], {
                        "attempt_number": row["attempt_number"],
                        "job_id": str(row["job_id"]),
                        "error_code": "publication.interrupted",
                    })
                    recovered += 1
                finally:
                    self._unlock_finding(connection, str(row["finding_id"]))
        return {"recovered": recovered}

    def status(self, finding_id: str) -> dict[str, Any]:
        finding = self.findings.get(finding_id)
        try:
            with self.engine.connect() as connection:
                attempts = connection.execute(
                    select(domain.finding_publication_attempts)
                    .where(domain.finding_publication_attempts.c.finding_id == finding_id)
                    .order_by(domain.finding_publication_attempts.c.attempt_number.desc())
                ).mappings().all()
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc
        return {
            "id": finding["id"],
            "job_id": finding["job_id"],
            "status": finding["status"],
            "version": finding["version"],
            "etag": finding["etag"],
            "github_comment_id": finding["github_comment_id"],
            "github_comment_url": finding["github_comment_url"],
            "publish_error": finding["publish_error"],
            "attempts": [_jsonable(dict(row)) for row in attempts],
        }

    def _record_request_changes(
        self,
        connection,
        actor: str,
        job: dict[str, Any],
        finding_id: str,
        review: dict[str, Any],
        language: PublicationLanguage,
        *,
        recovered: bool,
    ) -> dict[str, Any]:
        now = self._now()
        event = review.get("event") or "COMMENT"
        fallback = "self_authored_comment" if event == "COMMENT" else None
        connection.execute(update(domain.review_jobs).where(domain.review_jobs.c.id == job["id"]).values(
            request_changes_review_id=review["id"],
            request_changes_review_url=review["html_url"],
            request_changes_review_event=event,
            request_changes_review_fallback=fallback,
            review_status="changes_requested",
            updated_at=now,
        ))
        self._audit(
            connection,
            actor,
            "final_finding.request_changes_recovered" if recovered else "final_finding.request_changes_submitted",
            finding_id,
            job["workspace_id"],
            {
                "job_id": str(job["id"]),
                "review_id": review["id"],
                "review_url": review["html_url"],
                "event": event,
                "fallback": fallback,
                "language": language,
            },
        )
        return {
            **review,
            "event": event,
            "fallback": fallback,
            "already_requested": recovered,
            "recovered": recovered,
        }

    def request_changes(
        self,
        job_id: str,
        actor: str,
        language: PublicationLanguage = "en",
    ) -> dict[str, Any]:
        language = self._language(language)
        try:
            with self._job_guard(job_id):
                with self.engine.connect() as connection:
                    job = connection.execute(
                        select(domain.review_jobs).where(domain.review_jobs.c.id == job_id)
                    ).mappings().first()
                    if job is None:
                        raise PublicationError(404, "publication.job_not_found", "Review Job not found")
                    if job["status"] != "completed":
                        raise PublicationError(409, "publication.job_not_completed", "Review Job must be completed before Request changes")
                    if job["request_changes_review_id"]:
                        return {
                            "id": job["request_changes_review_id"],
                            "html_url": job["request_changes_review_url"],
                            "event": job["request_changes_review_event"],
                            "fallback": job["request_changes_review_fallback"],
                            "already_requested": True,
                        }
                    rows = connection.execute(
                        select(domain.findings).where(
                            domain.findings.c.job_id == job_id,
                            domain.findings.c.status == "changes_requested",
                        ).order_by(domain.findings.c.created_at, domain.findings.c.id)
                    ).mappings().all()
                    if not rows:
                        raise PublicationError(409, "publication.no_changes_requested", "No Findings are marked as changes requested")
                    if language != "en" and any(
                        language not in (row["translations"] or {}) for row in rows
                    ):
                        raise PublicationError(409, "publication.translation_missing", f"{language} translation is not available")
                    repository = connection.execute(
                        select(domain.repositories).where(domain.repositories.c.id == job["repository_id"])
                    ).mappings().one()
                repository_id = str(repository["id"])
                pull_request = self.github.get_pull_request(repository_id, job["pr_number"])
                if pull_request["head_sha"] != job["head_sha"]:
                    raise PublicationError(409, "publication.head_mismatch", "Live PR Head does not match the Review Job")
                marker = f"<!-- nexa-agent-runner:request-changes:{job_id} -->"
                existing = self.github.find_review_by_marker(repository_id, job["pr_number"], marker)
                if existing is not None:
                    with self.engine.begin() as connection:
                        return self._record_request_changes(
                            connection,
                            actor,
                            dict(job),
                            str(rows[0]["id"]),
                            existing,
                            language,
                            recovered=True,
                        )
                viewer = self.github.get_authenticated_user(repository_id)
                self_authored = viewer.casefold() == pull_request["author"].casefold()
                event = "COMMENT" if self_authored else "REQUEST_CHANGES"
                findings = [{**dict(row), "severity": row["severity"].upper()} for row in rows]
                body = build_request_changes_body(job_id, findings, language)
                if self_authored:
                    body = build_self_authored_review_body(body, language)
                review = self.github.create_review(
                    repository_id,
                    job["pr_number"],
                    job["head_sha"],
                    body,
                    event,
                )
                review["event"] = event
                with self.engine.begin() as connection:
                    current = connection.execute(
                        select(domain.review_jobs).where(domain.review_jobs.c.id == job_id).with_for_update()
                    ).mappings().one()
                    if current["request_changes_review_id"]:
                        return {
                            "id": current["request_changes_review_id"],
                            "html_url": current["request_changes_review_url"],
                            "event": current["request_changes_review_event"],
                            "fallback": current["request_changes_review_fallback"],
                            "already_requested": True,
                        }
                    return self._record_request_changes(
                        connection,
                        actor,
                        dict(current),
                        str(rows[0]["id"]),
                        review,
                        language,
                        recovered=False,
                    )
        except PublicationError:
            raise
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc
        except Exception as exc:
            raise PublicationError(502, "publication.github_failed", "GitHub Review submission failed") from exc

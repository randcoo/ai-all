from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.synthesis_contracts import (
    FindingEvidence,
    LocalizedFinding,
    finding_fingerprint,
    validate_repository_path,
)


class FinalFindingError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": "Final Finding error",
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }


def _etag(row: dict[str, Any]) -> str:
    payload = f"{row['id']}:{row['version']}:{row['updated_at'].isoformat()}"
    digest = hashlib.sha256(payload.encode()).hexdigest()[:32]
    return f'"{digest}"'


class FinalFindingService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _audit(self, connection, actor: str, action: str, finding_id: str, metadata: dict[str, Any] | None = None) -> None:
        row = connection.execute(
            select(domain.review_jobs.c.workspace_id, domain.findings.c.job_id)
            .select_from(domain.findings)
            .join(domain.review_jobs, domain.review_jobs.c.id == domain.findings.c.job_id)
            .where(domain.findings.c.id == finding_id)
        ).mappings().one()
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(),
            workspace_id=row["workspace_id"],
            actor_type="user",
            actor_user_id=actor,
            auth_method="api_key",
            request_id=str(uuid4()),
            action=action,
            target_type="finding",
            target_id=finding_id,
            metadata={"actor": actor, "job_id": str(row["job_id"]), **(metadata or {})},
        ))

    def _sources(self, connection, finding_id: str) -> list[dict[str, Any]]:
        rows = connection.execute(
            select(
                domain.review_synthesis_decisions.c.task_finding_id,
                domain.review_synthesis_decisions.c.decision,
                domain.review_synthesis_decisions.c.cluster_id,
                domain.review_synthesis_decisions.c.rationale,
                domain.review_finding_clusters.c.fingerprint,
            )
            .select_from(domain.review_synthesis_decisions)
            .outerjoin(
                domain.review_finding_clusters,
                (domain.review_finding_clusters.c.run_id == domain.review_synthesis_decisions.c.run_id)
                & (domain.review_finding_clusters.c.cluster_id == domain.review_synthesis_decisions.c.cluster_id),
            )
            .where(domain.review_synthesis_decisions.c.target_final_id == finding_id)
        ).mappings().all()
        manual = connection.execute(
            select(
                domain.finding_sources.c.task_finding_id,
                domain.finding_sources.c.decision,
                domain.finding_sources.c.metadata,
            ).where(domain.finding_sources.c.finding_id == finding_id)
        ).mappings().all()
        sources = [{
            "task_finding_id": str(row["task_finding_id"]),
            "decision": row["decision"],
            "cluster_id": str(row["cluster_id"]),
            "cluster_fingerprint": row["fingerprint"],
            "rationale": row["rationale"],
        } for row in rows]
        for row in manual:
            if not any(source["task_finding_id"] == str(row["task_finding_id"]) for source in sources):
                sources.append({
                    "task_finding_id": str(row["task_finding_id"]),
                    "decision": row["decision"],
                    "cluster_id": (row["metadata"] or {}).get("cluster_id"),
                    "cluster_fingerprint": None,
                    "rationale": (row["metadata"] or {}).get("rationale"),
                })
        return sources

    def _metadata(self, connection, row) -> dict[str, Any]:
        data = dict(row)
        data["id"] = str(data["id"])
        data["job_id"] = str(data["job_id"])
        data["synthesis_run_id"] = str(data["synthesis_run_id"]) if data["synthesis_run_id"] else None
        data["etag"] = _etag(data)
        data["sources"] = self._sources(connection, data["id"])
        return data

    def get(self, finding_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                row = connection.execute(
                    select(domain.findings).where(domain.findings.c.id == finding_id)
                ).mappings().first()
                if row is None:
                    raise FinalFindingError(404, "final_finding.not_found", "Final Finding not found")
                return self._metadata(connection, row)
        except FinalFindingError:
            raise
        except SQLAlchemyError as exc:
            raise FinalFindingError(503, "final_finding.storage_unavailable", "Final Finding storage is unavailable") from exc

    def list(self, job_id: str) -> list[dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                if connection.execute(select(domain.review_jobs.c.id).where(domain.review_jobs.c.id == job_id)).first() is None:
                    raise FinalFindingError(404, "final_finding.job_not_found", "Review Job not found")
                rows = connection.execute(
                    select(domain.findings).where(domain.findings.c.job_id == job_id)
                    .order_by(domain.findings.c.created_at, domain.findings.c.id)
                ).mappings().all()
                return [self._metadata(connection, row) for row in rows]
        except SQLAlchemyError as exc:
            raise FinalFindingError(503, "final_finding.storage_unavailable", "Final Finding storage is unavailable") from exc

    def _locked(self, connection, finding_id: str, if_match: str):
        row = connection.execute(
            select(domain.findings).where(domain.findings.c.id == finding_id).with_for_update()
        ).mappings().first()
        if row is None:
            raise FinalFindingError(404, "final_finding.not_found", "Final Finding not found")
        if not if_match or if_match != _etag(dict(row)):
            raise FinalFindingError(409, "final_finding.etag_mismatch", "If-Match does not match the current Final Finding")
        return row

    def update(self, finding_id: str, actor: str, changes: dict[str, Any], if_match: str) -> dict[str, Any]:
        allowed = {
            "severity", "issue_type", "title", "path", "line", "side", "body",
            "suggestion", "translations", "reviewer_note",
        }
        if set(changes) - allowed:
            raise FinalFindingError(400, "final_finding.fields_invalid", "Update contains unsupported fields")
        if any(value is None and key not in {"translations", "reviewer_note"} for key, value in changes.items()):
            raise FinalFindingError(400, "final_finding.null_invalid", "Finding content fields cannot be null")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                row = self._locked(connection, finding_id, if_match)
                if row["status"] in {"publishing", "published"}:
                    raise FinalFindingError(409, "final_finding.terminal", "Final Finding cannot be edited in its current state")
                values = dict(changes)
                if "path" in values:
                    try:
                        validate_repository_path(values["path"])
                    except ValueError as exc:
                        raise FinalFindingError(400, "final_finding.path_invalid", str(exc)) from exc
                if "line" in values and (type(values["line"]) is not int or values["line"] <= 0):
                    raise FinalFindingError(400, "final_finding.line_invalid", "line must be positive")
                if "severity" in values and values["severity"] not in {"p0", "p1", "p2", "p3"}:
                    raise FinalFindingError(400, "final_finding.severity_invalid", "severity is invalid")
                if "issue_type" in values and not re.fullmatch(r"[a-z][a-z0-9_]*", values["issue_type"]):
                    raise FinalFindingError(400, "final_finding.issue_type_invalid", "issue_type is invalid")
                if "side" in values and values["side"] not in {"left", "right"}:
                    raise FinalFindingError(400, "final_finding.side_invalid", "side is invalid")
                values.setdefault("translations", {})
                if values["translations"] is None:
                    values["translations"] = {}
                try:
                    for translation in values["translations"].values():
                        LocalizedFinding.model_validate(translation)
                except ValueError as exc:
                    raise FinalFindingError(400, "final_finding.translations_invalid", "Translations are invalid") from exc
                values.update(status="pending", version=row["version"] + 1, updated_at=now)
                if any(key in values for key in {"path", "line", "side", "issue_type"}):
                    values["fingerprint"] = finding_fingerprint(
                        values.get("path", row["path"]),
                        values.get("line", row["line"]),
                        values.get("side", row["side"]),
                        values.get("issue_type", row["issue_type"]),
                    )
                connection.execute(update(domain.findings).where(domain.findings.c.id == finding_id).values(**values))
                self._audit(connection, actor, "final_finding.updated", finding_id, {
                    "version": row["version"] + 1,
                    "reviewer_note": values.get("reviewer_note"),
                })
        except FinalFindingError:
            raise
        except SQLAlchemyError as exc:
            raise FinalFindingError(503, "final_finding.storage_unavailable", "Final Finding could not be updated") from exc
        return self.get(finding_id)

    def decide(self, finding_id: str, actor: str, decision: str, reviewer_note: str | None, if_match: str) -> dict[str, Any]:
        statuses = {"approved": "approved", "rejected": "rejected", "request_changes": "changes_requested"}
        if decision not in statuses:
            raise FinalFindingError(400, "final_finding.decision_invalid", "decision is invalid")
        now = self._now()
        try:
            with self.engine.begin() as connection:
                row = self._locked(connection, finding_id, if_match)
                if row["status"] in {"publishing", "published"}:
                    raise FinalFindingError(409, "final_finding.terminal", "Final Finding cannot be decided in its current state")
                if decision == "approved":
                    translations = row["translations"] or {}
                    try:
                        for language in ("zh", "ko"):
                            LocalizedFinding.model_validate(translations[language])
                    except (KeyError, ValueError) as exc:
                        raise FinalFindingError(409, "final_finding.translations_missing", "Approval requires complete zh and ko translations") from exc
                connection.execute(update(domain.findings).where(domain.findings.c.id == finding_id).values(
                    status=statuses[decision], reviewer_note=reviewer_note, version=row["version"] + 1, updated_at=now,
                ))
                self._audit(connection, actor, f"final_finding.{decision}", finding_id, {
                    "version": row["version"] + 1,
                    "reviewer_note": reviewer_note,
                })
        except FinalFindingError:
            raise
        except SQLAlchemyError as exc:
            raise FinalFindingError(503, "final_finding.storage_unavailable", "Final Finding decision could not be saved") from exc
        return self.get(finding_id)

    def create_manual(self, job_id: str, actor: str, payload: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        finding_id = uuid4()
        try:
            with self.engine.begin() as connection:
                job = connection.execute(
                    select(domain.review_jobs).where(domain.review_jobs.c.id == job_id).with_for_update()
                ).mappings().first()
                if job is None:
                    raise FinalFindingError(404, "final_finding.job_not_found", "Review Job not found")
                if not job["manual_synthesis"] or job["synthesis_status"] != "manual":
                    raise FinalFindingError(409, "final_finding.manual_disabled", "Manual Synthesis is not enabled")
                source_ids = payload.get("source_finding_ids") or []
                if len(set(source_ids)) != len(source_ids):
                    raise FinalFindingError(400, "final_finding.sources_invalid", "source_finding_ids must be unique")
                for source_id in source_ids:
                    exists = connection.execute(
                        select(domain.review_task_findings.c.id)
                        .join(domain.review_tasks)
                        .where(
                            domain.review_task_findings.c.id == source_id,
                            domain.review_tasks.c.job_id == job_id,
                        )
                    ).first()
                    if exists is None:
                        raise FinalFindingError(400, "final_finding.source_unknown", "A source Finding does not belong to this Job")
                path = payload["path"]
                if payload["severity"] not in {"p0", "p1", "p2", "p3"}:
                    raise FinalFindingError(400, "final_finding.severity_invalid", "severity is invalid")
                if not re.fullmatch(r"[a-z][a-z0-9_]*", payload["issue_type"]):
                    raise FinalFindingError(400, "final_finding.issue_type_invalid", "issue_type is invalid")
                if payload["side"] not in {"left", "right"}:
                    raise FinalFindingError(400, "final_finding.side_invalid", "side is invalid")
                if type(payload["line"]) is not int or payload["line"] <= 0:
                    raise FinalFindingError(400, "final_finding.line_invalid", "line must be positive")
                validate_repository_path(path)
                evidence = [
                    FindingEvidence.model_validate(item).model_dump(mode="json")
                    for item in payload.get("evidence") or []
                ]
                translations = {
                    language: LocalizedFinding.model_validate(value).model_dump(mode="json")
                    for language, value in (payload.get("translations") or {}).items()
                }
                connection.execute(insert(domain.findings).values(
                    id=finding_id,
                    job_id=job_id,
                    synthesis_run_id=None,
                    source_type="manual",
                    confidence=payload.get("confidence"),
                    needs_human_review=True,
                    evidence=evidence,
                    severity=payload["severity"],
                    issue_type=payload["issue_type"],
                    fingerprint=finding_fingerprint(path, payload["line"], payload["side"], payload["issue_type"]),
                    title=payload["title"],
                    path=path,
                    line=payload["line"],
                    side=payload["side"],
                    body=payload["body"],
                    suggestion=payload["suggestion"],
                    translations=translations,
                    status="pending",
                    created_at=now,
                    updated_at=now,
                ))
                for source_id in source_ids:
                    connection.execute(insert(domain.finding_sources).values(
                        finding_id=finding_id,
                        task_finding_id=source_id,
                        decision="needs_human_review",
                        metadata={"rationale": payload.get("rationale", "Manual source link")},
                    ))
                self._audit(connection, actor, "final_finding.manual_created", str(finding_id), {
                    "job_id": str(job_id),
                    "reviewer_note": payload.get("rationale"),
                })
        except FinalFindingError:
            raise
        except (ValueError, KeyError) as exc:
            raise FinalFindingError(400, "final_finding.invalid", "Manual Final Finding is invalid") from exc
        except SQLAlchemyError as exc:
            raise FinalFindingError(503, "final_finding.storage_unavailable", "Manual Final Finding could not be created") from exc
        return self.get(str(finding_id))

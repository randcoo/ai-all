from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Any, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, model_validator


Severity = Literal["P0", "P1", "P2", "P3"]
Side = Literal["LEFT", "RIGHT"]
SourceType = Literal["task", "synthesis"]
DecisionType = Literal["accepted", "merged", "rewritten", "rejected", "needs_human_review"]
_ISSUE_TYPE = re.compile(r"^[a-z][a-z0-9_]*$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
Identifier = Annotated[str, Field(pattern=_UUID)]


class SynthesisValidationError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LocalizedFinding(ContractModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10_000)
    suggestion: str = Field(min_length=1, max_length=10_000)


class RepositoryInput(ContractModel):
    full_name: str = Field(min_length=1, max_length=1024)
    base_branch: str = Field(min_length=1, max_length=255)


class PullRequestInput(ContractModel):
    number: int = Field(gt=0)
    title: str
    body: str


class TaskInput(ContractModel):
    id: Identifier
    role: str = Field(min_length=1, max_length=80)
    required: bool
    status: Literal["completed", "failed"]
    summary: str
    provider_code: str = Field(min_length=1, max_length=80)
    model_profile_id: Identifier
    model: str = Field(min_length=1, max_length=255)


class TaskFindingInput(ContractModel):
    id: Identifier
    task_id: Identifier
    severity: Severity
    issue_type: str = Field(pattern=_ISSUE_TYPE, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=1024)
    line: int = Field(gt=0)
    side: Side
    body: str = Field(min_length=1, max_length=10_000)
    suggestion: str = Field(min_length=1, max_length=10_000)
    fingerprint: str = Field(min_length=1, max_length=128)
    possible_duplicate: bool

    @model_validator(mode="after")
    def validate_path(self) -> TaskFindingInput:
        validate_repository_path(self.path)
        return self


class ClusterInput(ContractModel):
    cluster_id: Identifier
    fingerprint: str = Field(min_length=1, max_length=128)
    task_finding_ids: list[Identifier] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_sources(self) -> ClusterInput:
        if len(set(self.task_finding_ids)) != len(self.task_finding_ids):
            raise ValueError("cluster task_finding_ids must be unique")
        return self


class ExcerptInput(ContractModel):
    excerpt_id: Identifier
    path: str = Field(min_length=1, max_length=1024)
    start_line: int = Field(gt=0)
    end_line: int = Field(gt=0)
    content: str

    @model_validator(mode="after")
    def validate_excerpt(self) -> ExcerptInput:
        validate_repository_path(self.path)
        if self.end_line < self.start_line:
            raise ValueError("end_line must be greater than or equal to start_line")
        return self


class SynthesisPolicy(ContractModel):
    required_task_roles: list[str]
    enabled_issue_types: list[str]
    allow_new_findings: bool
    default_language: Literal["en"]


class SynthesisInput(ContractModel):
    contract_version: Literal[1]
    job_id: Identifier
    head_sha: str = Field(pattern=_SHA)
    repository: RepositoryInput
    pull_request: PullRequestInput
    diff: str
    tasks: list[TaskInput]
    task_findings: list[TaskFindingInput]
    clusters: list[ClusterInput]
    source_excerpts: list[ExcerptInput]
    policy: SynthesisPolicy


class SynthesisDecision(ContractModel):
    source_finding_id: Identifier
    decision: DecisionType
    target_final_id: Identifier | None = None
    cluster_id: Identifier
    rationale: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def validate_target(self) -> SynthesisDecision:
        if self.decision == "rejected" and self.target_final_id is not None:
            raise ValueError("rejected decision must not have target_final_id")
        if self.decision != "rejected" and self.target_final_id is None:
            raise ValueError("non-rejected decision requires target_final_id")
        return self


class FindingEvidence(ContractModel):
    excerpt_id: Identifier
    path: str = Field(min_length=1, max_length=1024)
    start_line: int = Field(gt=0)
    end_line: int = Field(gt=0)
    explanation: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def validate_evidence(self) -> FindingEvidence:
        validate_repository_path(self.path)
        if self.end_line < self.start_line:
            raise ValueError("end_line must be greater than or equal to start_line")
        return self


class FinalFindingOutput(ContractModel):
    id: Identifier
    severity: Severity
    issue_type: str = Field(pattern=_ISSUE_TYPE, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    path: str = Field(min_length=1, max_length=1024)
    line: int = Field(gt=0)
    side: Side
    body: str = Field(min_length=1, max_length=10_000)
    suggestion: str = Field(min_length=1, max_length=10_000)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool
    source_type: SourceType
    evidence: list[FindingEvidence]
    translations: dict[Literal["zh", "ko"], LocalizedFinding]

    @model_validator(mode="after")
    def validate_final(self) -> FinalFindingOutput:
        validate_repository_path(self.path)
        if self.source_type == "synthesis" and (
            not self.evidence or not self.needs_human_review
        ):
            raise ValueError("synthesis finding requires evidence and human review")
        return self


class SynthesisOutput(ContractModel):
    contract_version: Literal[1]
    job_id: Identifier
    head_sha: str = Field(pattern=_SHA)
    summary: str = Field(min_length=1, max_length=20_000)
    decisions: list[SynthesisDecision]
    final_findings: list[FinalFindingOutput]


def validate_repository_path(path: str) -> None:
    if path.startswith("/") or "\\" in path or "\x00" in path:
        raise ValueError("path must be a repository-relative POSIX path")
    if any(part in {"", ".", ".."} for part in path.split("/")):
        raise ValueError("path must not contain empty, '.' or '..' segments")


def canonical_json(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def content_hash(value: Any) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def finding_fingerprint(path: str, line: int, side: str, issue_type: str) -> str:
    return content_hash(
        {
            "path": path,
            "line": line,
            "side": side.lower(),
            "issue_type": issue_type,
        }
    )


def cluster_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for finding in findings:
        grouped.setdefault(finding["fingerprint"], []).append(finding)
    clusters = []
    for fingerprint in sorted(grouped):
        rows = sorted(grouped[fingerprint], key=lambda row: row["id"])
        clusters.append(
            {
                "cluster_id": str(
                    uuid5(NAMESPACE_URL, f"nexa:review-cluster:{fingerprint}")
                ),
                "fingerprint": fingerprint,
                "task_finding_ids": [row["id"] for row in rows],
            }
        )
    return clusters


def validate_synthesis_output(
    input_data: SynthesisInput | dict[str, Any],
    output_data: SynthesisOutput | dict[str, Any],
) -> None:
    source = (
        input_data
        if isinstance(input_data, SynthesisInput)
        else SynthesisInput.model_validate(input_data)
    )
    output = (
        output_data
        if isinstance(output_data, SynthesisOutput)
        else SynthesisOutput.model_validate(output_data)
    )
    errors: list[str] = []
    if output.job_id != source.job_id or output.head_sha != source.head_sha:
        errors.append("output job_id/head_sha does not match immutable input")

    tasks = {task.id: task for task in source.tasks}
    findings = {finding.id: finding for finding in source.task_findings}
    if len(tasks) != len(source.tasks):
        errors.append("input Task IDs must be unique")
    if len(findings) != len(source.task_findings):
        errors.append("input Task Finding IDs must be unique")
    for finding in source.task_findings:
        if finding.task_id not in tasks:
            errors.append(f"Task Finding {finding.id} references an unknown Task")
        if finding.issue_type not in source.policy.enabled_issue_types:
            errors.append(f"Task Finding {finding.id} issue_type is outside policy taxonomy")
        expected = finding_fingerprint(
            finding.path, finding.line, finding.side, finding.issue_type
        )
        if finding.fingerprint != expected:
            errors.append(f"Task Finding {finding.id} fingerprint is inconsistent")

    clusters: dict[str, ClusterInput] = {}
    memberships: dict[str, str] = {}
    for cluster in source.clusters:
        if cluster.cluster_id in clusters:
            errors.append(f"duplicate cluster_id {cluster.cluster_id}")
        clusters[cluster.cluster_id] = cluster
        for finding_id in cluster.task_finding_ids:
            if finding_id not in findings:
                errors.append(f"cluster {cluster.cluster_id} references unknown Finding {finding_id}")
                continue
            if finding_id in memberships:
                errors.append(f"Task Finding {finding_id} appears in more than one cluster")
            memberships[finding_id] = cluster.cluster_id
            if findings[finding_id].fingerprint != cluster.fingerprint:
                errors.append(f"cluster {cluster.cluster_id} fingerprint does not match source {finding_id}")
    for finding_id in findings:
        if finding_id not in memberships:
            errors.append(f"Task Finding {finding_id} does not appear in exactly one cluster")

    excerpts = {excerpt.excerpt_id: excerpt for excerpt in source.source_excerpts}
    if len(excerpts) != len(source.source_excerpts):
        errors.append("source excerpt IDs must be unique")

    finals = {finding.id: finding for finding in output.final_findings}
    if len(finals) != len(output.final_findings):
        errors.append("Final Finding IDs must be unique")

    decisions_by_source: dict[str, list[SynthesisDecision]] = {}
    targets: dict[str, list[SynthesisDecision]] = {}
    for decision in output.decisions:
        decisions_by_source.setdefault(decision.source_finding_id, []).append(decision)
        if decision.source_finding_id not in findings:
            errors.append(f"decision references unknown source {decision.source_finding_id}")
        if decision.cluster_id not in clusters:
            errors.append(f"decision references unknown cluster {decision.cluster_id}")
        elif (
            decision.source_finding_id in findings
            and memberships.get(decision.source_finding_id) != decision.cluster_id
        ):
            errors.append(f"decision source {decision.source_finding_id} belongs to another cluster")
        if decision.decision == "rejected":
            if decision.target_final_id is not None:
                errors.append("rejected decision must not target a Final Finding")
            continue
        if decision.target_final_id not in finals:
            errors.append(f"decision targets unknown Final Finding {decision.target_final_id}")
        else:
            targets.setdefault(decision.target_final_id, []).append(decision)
            source_finding = findings.get(decision.source_finding_id)
            final = finals[decision.target_final_id]
            if source_finding and final.severity != source_finding.severity and not decision.rationale.strip():
                errors.append("severity changes require rationale")

    for finding_id in findings:
        count = len(decisions_by_source.get(finding_id, []))
        if count != 1:
            errors.append(f"Task Finding {finding_id} must have exactly one decision")

    for final in output.final_findings:
        if final.issue_type not in source.policy.enabled_issue_types:
            errors.append(f"Final Finding {final.id} issue_type is outside policy taxonomy")
        final_decisions = targets.get(final.id, [])
        if final.source_type == "task":
            if not final_decisions:
                errors.append(f"task Final Finding {final.id} has no non-rejected source decision")
            elif len({decision.cluster_id for decision in final_decisions}) == 1:
                cluster = clusters.get(final_decisions[0].cluster_id)
                expected = finding_fingerprint(
                    final.path, final.line, final.side, final.issue_type
                )
                if cluster and cluster.fingerprint != expected:
                    errors.append(f"Final Finding {final.id} fingerprint is inconsistent with its cluster")
        elif final.source_type == "synthesis" and final_decisions:
            errors.append(f"synthesis Final Finding {final.id} must not consume raw source decisions")
        if len({decision.cluster_id for decision in final_decisions}) > 1:
            if not final.evidence or not final.needs_human_review:
                errors.append(f"cross-cluster Final Finding {final.id} requires evidence and human review")
        for evidence in final.evidence:
            excerpt = excerpts.get(evidence.excerpt_id)
            if excerpt is None:
                errors.append(f"Final Finding {final.id} references unknown excerpt {evidence.excerpt_id}")
                continue
            if (
                evidence.path != excerpt.path
                or evidence.start_line != excerpt.start_line
                or evidence.end_line != excerpt.end_line
            ):
                errors.append(f"Final Finding {final.id} evidence location does not match excerpt {evidence.excerpt_id}")

    if not source.policy.allow_new_findings and any(
        finding.source_type == "synthesis" for finding in output.final_findings
    ):
        errors.append("policy forbids new synthesis findings")

    if errors:
        raise SynthesisValidationError(errors)


def parse_synthesis_output(raw_output: str, input_data: SynthesisInput | dict[str, Any]) -> SynthesisOutput:
    text = raw_output.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        payload = json.loads(text)
        output = SynthesisOutput.model_validate(payload)
        validate_synthesis_output(input_data, output)
    except json.JSONDecodeError as exc:
        raise SynthesisValidationError(["Provider output is not valid JSON"]) from exc
    except Exception as exc:
        if isinstance(exc, SynthesisValidationError):
            raise
        errors = [
            f"{'.'.join(str(part) for part in error.get('loc', ()))}: {error.get('msg', 'invalid value')}"
            for error in exc.errors()
        ] if hasattr(exc, "errors") else [str(exc)]
        raise SynthesisValidationError(errors) from exc
    return output

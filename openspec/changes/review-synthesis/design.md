# Design: Strong-model Review Synthesis and Final Finding review

## Context

The PostgreSQL baseline already models Review Jobs, Tasks, raw Task Findings, Synthesis Runs, source decisions, and Final Findings in the shared `findings` table. It lacks Final Finding versions/ETags, normalized conflict-cluster lineage, and a single-active-Run guard; migration `0004_review_synthesis_integrity` adds exactly those gaps. Provider Execution validates and stores raw Task output; Review Queue derives `aggregating` after required Tasks finish. The remaining seam is a control-plane Synthesis module that turns those immutable snapshots into validated Final Findings and a human review workflow. The approved Wayfinder contract remains authoritative.

## Goals / Non-Goals

**Goals**

- Reuse exact Credential, Prompt, Model Profile, Provider adapter, and Temporary Provider Home behavior.
- Build deterministic input and evidence at the pinned Head SHA.
- Validate all output cross-references before any Final Finding is persisted.
- Preserve raw evidence, source decisions, repair/retry history, and human approval.

**Non-Goals**

- Automatic GitHub publication, automatic approval, confidence auto-tuning, cross-Job learning, repository cloning, new queue services, and Kubernetes deployment.
- Replacing raw Task Findings with model output or treating a failed Synthesis as a strong-model conclusion.

## Decisions

### 1. Control-plane deep module

`ReviewSynthesisService.synthesize(job_id, model_profile_id, prompt_version_id, repository_path)` owns eligibility, input construction, configuration snapshot, Provider calls, validation, repair, retries, and atomic persistence. `enable_manual_fallback(job_id, actor)` owns the explicit human fallback transition. A separate `FinalFindingService` owns list/read/edit/decision/manual-create operations and ETags.

Alternatives considered:

1. **Dedicated control-plane module (selected):** matches the agreed aggregation architecture and keeps Provider/validation complexity behind one interface.
2. **Synthesis inside a Reviewer Worker:** rejected because it couples control-plane aggregation to Pod lifecycle and weakens cross-Task visibility.
3. **Deterministic-only merge:** rejected because it cannot validate conflicting claims or add evidence-backed findings.

### 2. Immutable input and evidence

The service locks the Job for eligibility, loads all Tasks and raw Findings, clusters by normalized path/line/side/issue type, and creates stable UUID cluster IDs. It verifies the prepared repository is under `WORK_ROOT`, rejects escaping symlinks, and checks `git rev-parse HEAD` with a minimal environment. Excerpts are bounded repository-relative slices around raw Finding locations; the complete backend-generated diff is always included. Canonical JSON uses sorted keys, UTF-8, compact separators, and SHA-256.

PR title/body are added to the Job request snapshot at creation. Existing callers may omit them and receive empty strings.

### 3. Provider invocation

The selected Model Profile and published Prompt Template are snapshotted into the Run. The Job creator's exact active Credential is resolved before every Provider/repair invocation. Qoder/Codex receive the same fixed argv, read-only policy, timeout, minimal environment, and `0700` Temporary Provider Home as Task execution. Codex still fails closed without its trusted profile.

The built-in fallback prompt is not used: a published Synthesis Prompt Template is required so Provider behavior is versioned and auditable.

### 4. Structured contracts and validation

Add version-1 input/output JSON Schema assets and matching Pydantic models. Shape validation is followed by deterministic cross-reference validation: Job/Head identity, one decision per source, valid cluster/source/target/evidence IDs, unique Final IDs, complete lineage, safe paths/lines/sides, taxonomy/severity, confidence, translations, severity-change rationale, and evidence requirements for new or cross-cluster findings.

A validation error is structured and sanitized. The single repair call receives the original output plus these errors. No partial output is written.

### 5. Retry and persistence

Transient Provider failures use three total attempts. Repair is limited to one output-validation retry and does not reset the Provider attempt budget. A Run records Provider attempts, repair count, input/output hashes, duration, validation result, and sanitized error code.

Accepted Final Findings, source decisions, Run completion, and Job state commit in one PostgreSQL transaction. A Job-row lock prevents concurrent active Runs; duplicate starts return 409. Raw Task Findings and clusters are never deleted or relabeled.

### 6. Failure and manual fallback

Permanent or exhausted failure marks the Run failed and Job `partial_failed`. `enable_manual_fallback` requires a failed/partial-failed Job, records the actor, sets `manual_synthesis=true` and `synthesis_status=manual`, and leaves raw evidence unchanged. Manual Final Findings use `source_type=manual`, no Synthesis Run, explicit source links, and start `pending`.

### 7. Human Final Finding workflow

Final Finding reads include source decisions and evidence. Updates require `If-Match`, increment version, reset status to `pending`, and clear stale translations. Decisions are `approved`, `rejected`, or `request_changes`; they only change review state and Audit. Publishing/published findings are immutable. No endpoint in this change calls GitHub.

### 8. API and errors

- `POST /api/agent-runner/v1/review-jobs/{job_id}/synthesis`
- `GET /api/agent-runner/v1/review-jobs/{job_id}/synthesis-runs`
- `GET /api/agent-runner/v1/synthesis-runs/{run_id}`
- `POST /api/agent-runner/v1/review-jobs/{job_id}/manual-synthesis`
- `GET /api/agent-runner/v1/review-jobs/{job_id}/final-findings`
- `GET/PATCH /api/agent-runner/v1/final-findings/{finding_id}`
- `POST /api/agent-runner/v1/final-findings/{finding_id}/decision`
- `POST /api/agent-runner/v1/review-jobs/{job_id}/final-findings` for manual creation

All routes require `X-API-Key`; updates require `If-Match`. Errors use `application/problem+json` with stable codes and no Secret, full Prompt, or raw stderr.

## Data Flow

```mermaid
flowchart LR
    Job[Review Job aggregating] --> Input[Immutable input + excerpts + hash]
    Input --> Run[Synthesis Run running]
    Run --> Provider[Strong Qoder/Codex]
    Provider --> Validate{Deterministic validation}
    Validate -->|invalid| Repair[One repair]
    Repair --> Validate
    Validate -->|valid| Commit[(Final Findings + Decisions + Run)]
    Validate -->|still invalid| Failed[Run failed / Job partial_failed]
    Provider -->|transient| Retry[Up to three attempts]
    Retry --> Provider
    Failed --> Manual[Human manual fallback]
    Commit --> Human[Human review and approval gate]
    Manual --> Human
```

## Verification

- Unit tests for canonical hashing, clustering, schema shape, every deterministic cross-reference rule, repair limit, and retry classification.
- PostgreSQL tests for eligibility, snapshot pinning, concurrent Run prevention, atomic rollback, source lineage, manual fallback, ETags, state guards, and audit redaction.
- API tests for authentication, 400/404/409/503 problem responses, metadata-only payloads, and no GitHub side effects.
- Full backend regression and OpenSpec strict validation before archive.

## Risks / Trade-offs

- **Strong Provider latency:** synchronous control-plane execution uses the existing bounded subprocess timeout; no new queue is introduced.
- **Evidence freshness:** repository Head and symlink checks pin excerpts to the Job SHA; mismatches fail before invocation.
- **At-least-once Provider cost:** duplicate active Runs are rejected and persistence is atomic, but a process crash after Provider output may require a human retry.
- **Schema drift:** migration `0004_review_synthesis_integrity` adds `findings.version`, normalized Run-scoped conflict clusters/sources, and a partial unique index for one running Synthesis Run per Job. Existing raw and Final Finding rows remain compatible.

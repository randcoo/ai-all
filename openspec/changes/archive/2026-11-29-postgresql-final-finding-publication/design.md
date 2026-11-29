# Design: PostgreSQL Final Finding publication

## Context

The PostgreSQL baseline already stores Final Findings in `agent_runner.findings`, durable publication Attempts in `agent_runner.finding_publication_attempts`, and Request changes results on Review Jobs. The legacy SQLite publisher defines product behavior for approval, concise inline Markdown, markers, retry, and self-authored fallback; its formatting/payload helpers are reusable, but its ambient `gh` CLI adapter is not suitable for host-bound GHES credentials. GitHub App routing stores GHES Enterprise/Installation/Workspace binding metadata and duck-typed token providers, so this change adds a publication-facing REST adapter rather than routing PostgreSQL findings through SQLite or public GitHub CLI auth.

## Goals / Non-Goals

**Goals**

- Publish only explicitly approved Final Findings, with atomic claims and durable Attempts.
- Pin Repository, PR, Head SHA, path, line, side, and language for every GitHub call.
- Make retries idempotent and errors/audit secret-safe.
- Support one Request changes Review per Job with self-authored COMMENT fallback.

**Non-Goals**

- Automatic approval/publication, editing published findings, browser login, new external queues, GitHub.com support for GHES bindings, or Kubernetes deployment.
- Replacing the legacy SQLite demo publisher or the human Final Finding review workflow.

## Decisions

### 1. One deep publication module

`FinalFindingPublicationService` owns claim, Attempt creation, identity resolution, rendering, marker preflight, GitHub invocation, final state, retry, and audit. Callers use `publish`, `publish_batch`, `retry_failed`, `status`, and `request_changes`; they do not assemble GitHub requests or update finding state directly.

Alternatives considered:

1. **Dedicated PostgreSQL publication module (selected):** preserves atomic state and keeps GitHub specifics behind one adapter.
2. **Reuse SQLite publication functions directly:** rejected because it would couple canonical findings to legacy tables and duplicate state.
3. **Publish from Reviewer Pods:** rejected because publication is a control-plane/human-approved action and must not depend on Worker lifecycle.

### 2. Publication adapter seam

`GitHubPublicationAdapter` resolves the Workspace-bound GHES Installation token or explicit Service Account token and exposes only the operations needed here: current PR metadata, comment/review marker lookup, inline comment creation, and Review creation. Repository and Installation must share the same Enterprise. Production wiring uses an RS256 App JWT client and an `env://`/`file://` Secret resolver. App token failure never silently changes identity. Adapter errors are normalized to sanitized permanent/transient codes.

### 3. Atomic claim and external call

A transaction locks the Final Finding, validates eligibility, increments its version, transitions it to `publishing`, creates the next Attempt with pinned Head/language, and audits the claim. A session-level Finding advisory lock remains held across the bounded GitHub call, while no database transaction remains open. A second transaction locks the Attempt/Finding and records either `published` with GitHub ID/URL or `failed` with a sanitized error. Crashes between call and finalization are recovered through marker preflight and the stale-Attempt endpoint, which cannot reap a live lock holder.

### 4. Idempotency and language

The marker is deterministic from Final Finding ID, Job Head SHA, and language. Before posting, the adapter lists PR comments and matches the exact marker line, paginating until an empty or repeated page. A successful response persists the comment ID/URL. Batch operations return per-finding results and never roll back unrelated successes. Published findings are returned as already-published idempotent successes.

Rendering uses concise Markdown with severity, title, body, suggestion, and marker; it omits redundant file/line metadata because the comment is already inline. `zh`/`ko` require the approved translation and never silently fall back to English.

### 5. Request changes

Request changes reads only `changes_requested` Final Findings for the Job, verifies the live PR Head matches the pinned Job Head, and submits one Review with the selected language. A Job-level session advisory lock serializes submitters without holding a database transaction during network calls. If the PR author is the authenticated GitHub user using case-insensitive login comparison, the event becomes `COMMENT` and the response includes `self_authored_comment`. A stored Review ID/URL and exact marker preflight prevent duplicate submission.

### 6. State and recovery

Eligible states are `approved` for first publication and `failed` for explicit retry. `publishing` is single-flight; `published` is terminal. GitHub validation/auth/configuration errors are permanent, while transport/rate-limit failures may be retried without exposing raw responses. Review Job `review_status` is derived from Final Finding publication/review outcomes.

## Data Flow

```mermaid
flowchart LR
    Approved[Approved Final Finding] --> Claim[(Atomic claim + Attempt)]
    Claim --> Identity[GHES token adapter]
    Identity --> Preflight[Head + marker preflight]
    Preflight --> GitHub[Inline comment API]
    GitHub -->|confirmed| Published[(published + GitHub ID/URL)]
    GitHub -->|error| Failed[(failed + sanitized code)]
    Failed --> Retry[Explicit retry]
    Retry --> Claim
    Changes[changes_requested Findings] --> Review[One pinned Review]
    Review -->|self authored| Comment[COMMENT fallback]
```

## Verification

- Unit tests for markers, rendering, language validation, adapter error normalization, and state transitions.
- PostgreSQL tests for row-lock claims, concurrent publishers, Attempt numbering, rollback, retry, batch isolation, Request changes idempotency, and audit redaction using the Runtime role.
- API tests for authentication, 400/404/409/422/503 problem responses, language selection, metadata-only payloads, and no automatic publication.
- Live GHES acceptance remains blocked until an App Installation or Service Account and repository binding are supplied; fake adapters verify orchestration only.

## Risks / Trade-offs

- **Lost GitHub response:** marker preflight and durable Attempts prevent duplicates but may require explicit recovery.
- **PR Head movement:** fail closed rather than attach a pinned finding to the wrong code.
- **External latency:** calls remain bounded and outside database transactions; no new queue is introduced.
- **Schema drift:** implementation first verifies existing Attempt/Job fields and adds only a tested migration for proven missing state.

# Design

## Context

See [proposal.md](proposal.md) and [the Review Task Queue capability spec](specs/agent-runner/review-task-queue/spec.md). The PostgreSQL baseline already has all queue tables and constraints. This change adds behavior only; Provider execution and Finding persistence are separate changes.

## Goals / Non-Goals

**Goals:**

- Immutable Plan/Job/Task configuration and credential snapshots.
- Correct SKIP LOCKED claims, one Task per Worker, Lease/heartbeat/recovery, Attempts, retry, and parent state.
- Metadata-only API and audit.

**Non-Goals:**

- Qoder/Codex subprocesses, raw Findings, Synthesis, publication, frontend UI, or SQLite cutover.
- Dynamic Worker scaling, HPA, nested containers, or distributed coordination beyond PostgreSQL locks/leases.

## Decisions

### 1. Atomic Job snapshot transaction

Job creation locks the creator's active Credential rows, validates every Plan Item reference, builds Model/Prompt/Skill/Credential snapshots, inserts the Job and Tasks, and commits atomically. No partial Job survives missing configuration.

### 2. Snapshot contents

Task snapshots contain non-secret Model/Prompt/Skill metadata, checksums, resolved Prompt variables, selected Provider adaptation, and Credential ID/version/owner/KEK/status. Raw Secret values are never stored in Task rows.

### 3. SKIP LOCKED claim

Claim selects one queued Task with `FOR UPDATE SKIP LOCKED`, ordered by required desc, Plan order, retry time, queue time, and ID. The Worker row is locked and must have no current Task. Claim creates an Attempt and sets a 60-second Lease in the same transaction.

### 4. Heartbeat and Reaper

Heartbeat extends the Lease only when Worker ID and running status match. The Reaper treats expired Leases as transient failures, records the Attempt error, clears Worker assignment, and applies retry budget.

### 5. Retry and parent state

Transient failures decrement `auto_retry_remaining`; permanent or exhausted failures become terminal. Human retry resets the budget to three without changing snapshots. Parent state is recomputed after every terminal transition: required failure → `partial_failed`; all required terminal without required failure → `aggregating`; first claim → `running`.

### 6. Execution seam

The queue exposes `complete` and `fail` operations but does not invoke Providers. A later Provider execution module calls these operations with structured results/errors.

## Risks / Trade-offs

- **Lease expiry during long Provider calls** → Heartbeats and bounded execution are required in the Provider change.
- **At-least-once recovery** → Attempts and idempotent completion limit duplicate side effects; publication remains separately deduplicated.
- **Snapshot size** → Store metadata/checksums and resolved variables, not Secret material.
- **Concurrent Job creation** → Unique Job/Task constraints and atomic rollback prevent partial snapshots.

## Migration Plan

No migration is required. Deploy with `DATABASE_URL`; the existing SQLite demo remains unchanged until a later cutover change.

## Open Questions

None.

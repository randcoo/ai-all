# Design

## Context

See [proposal.md](proposal.md) and [the Provider Execution capability spec](specs/agent-runner/provider-execution/spec.md). The queue, credential, Prompt/Skill, and structured Review modules already exist. This change connects them behind one execution module and adds raw Finding persistence.

## Goals / Non-Goals

**Goals:**

- Execute owned running Tasks with exact credential and manifest snapshots.
- Fixed Qoder/Codex adapters, isolated Homes, heartbeats, structured validation, atomic completion, and sanitized failures.
- An authenticated Worker execution route.

**Non-Goals:**

- Repository cloning, GitHub publication, Synthesis, frontend UI, browser login, or Kubernetes deployment.
- Arbitrary Provider flags, shell access, or repository-controlled permission profiles.

## Decisions

### 1. One deep execution module

`ProviderExecution.execute(task_id, worker_id, repository_path)` owns credential resolution, Prompt rendering, Home creation, adapter selection, heartbeat, output parsing, persistence, and failure classification. Callers do not implement those steps.

### 2. Trusted repository path

The Worker supplies a prepared repository path. The module requires it to resolve under `WORK_ROOT`, rejects symlinks that escape the repository, and never accepts a repository path from PR content.

### 3. Adapter seam

`ProviderAdapter.run(request) -> ProviderResult` is implemented by Qoder and Codex adapters. Tests inject fake adapters; production uses fixed subprocess commands.

### 4. Qoder safety

Qoder receives only its PAT and temporary config directory. The adapter retains `Read,Grep,Glob`, strict MCP config, user-only settings, trusted PreToolUse path guard, no session persistence, fixed model, and process-group timeout.

### 5. Codex fail-closed profile

Codex receives only its API key and temporary `CODEX_HOME`. A trusted operator-provided permission profile is copied into the Home and selected explicitly. Without that profile, execution returns 503 because native read-only sandboxing alone does not provide repository-only reads.

### 6. Structured output and issue taxonomy

Both adapters return the existing `StructuredReview` shape. `FindingInput` gains `issue_type` with default `other`; the JSON Schema gains the same field. Raw fingerprints use normalized path, line, side, and issue type.

### 7. Atomic completion

`ReviewQueueService.complete_with_findings` inserts raw Task Findings, marks the Attempt succeeded, completes the Task, releases the Worker, recomputes parent state, and audits in one transaction. Duplicate completion is rejected by the running/Worker guard.

### 8. Heartbeat and failure policy

A heartbeat thread renews the Lease every 15 seconds during execution. Timeout/transport errors are transient; invalid output, auth, revoked/expired credential, missing profile, and unsafe repository paths are permanent. Raw Provider stderr is never persisted.

## Risks / Trade-offs

- **Long-running Provider calls** → Heartbeat plus process-group timeout; K8s validation remains a later deployment change.
- **Codex profile misconfiguration** → Fail closed and require operator-managed profile.
- **At-least-once retries** → Atomic completion prevents duplicate persisted Findings, though Provider cost may repeat.
- **Untrusted repository path** → Confine to `WORK_ROOT` and re-check symlinks.

## Migration Plan

No database migration is required. Add the execution module and routes, then validate Qoder locally and Codex with a trusted profile. Kubernetes Worker validation follows in the deployment change.

## Open Questions

None.

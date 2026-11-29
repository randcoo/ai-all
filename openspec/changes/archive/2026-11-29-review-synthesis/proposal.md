# Change: Strong-model Review Synthesis and Final Finding review

## Why

Review Tasks currently produce raw Findings independently. Nexa needs a control-plane aggregation step that compares conflicting outputs, validates evidence and source lineage, lets a stronger model rewrite or add findings, and presents a traceable Final Finding set for human approval without publishing automatically.

## What Changes

- Add a Review Synthesis capability that builds an immutable, hashed input from a Review Job, its Tasks, raw Task Findings, fingerprint clusters, diff, and pinned repository excerpts.
- Invoke a Workspace-selected strong Model Profile through the existing isolated Qoder/Codex adapters and exact Creator Credential snapshot.
- Validate Provider output deterministically, allow one structured repair retry, and apply the standard three-attempt transient Provider retry policy.
- Atomically persist validated Final Findings and per-source Synthesis Decisions while preserving raw Task Findings and conflict clusters.
- Add explicit failed/manual Synthesis fallback so a human can create, edit, merge, reject, approve, or request changes on Final Findings without labeling raw output as a strong-model conclusion.
- Add metadata-only Synthesis and Final Finding APIs with source lineage, ETags, state guards, sanitized errors, and Audit Events.
- Keep GitHub publication outside this change; every Final Finding remains subject to human approval and the later PostgreSQL publication workflow.

## Capabilities

### New Capabilities

- `agent-runner/review-synthesis`: immutable input, strong Provider execution, deterministic validation, repair/retry, atomic output, failure fallback, and audit.
- `agent-runner/final-finding-review`: human/manual Final Finding lifecycle, source lineage, approval gate, optimistic concurrency, and metadata-only API.

### Modified Capabilities

- `agent-runner/review-task-queue`: retain PR title/body in the Job request snapshot and expose aggregation state needed by Synthesis.

## Impact

- Extends the existing PostgreSQL baseline, Review Queue, Prompt Template, Model Profile, Provider Credential, and Provider Execution modules. Migration `0004_review_synthesis_integrity` adds Final Finding versions, normalized conflict-cluster lineage, and a single-active-Run guard.
- Adds backend Synthesis contracts, services, routers, and unit/PostgreSQL/API tests.
- Adds no Redis, external queue, browser login, automatic approval, automatic GitHub publication, or Kubernetes deployment.
- Real Provider acceptance still requires valid Qoder/Codex Credentials and, for Codex, an Operator-managed permission profile.

Primary references: [Synthesis contract](../../../../docs/wayfinder/assets/synthesis-contract-design.md), [Provider Execution canonical spec](../../../specs/agent-runner/provider-execution/spec.md), and [Review Task Queue canonical spec](../../../specs/agent-runner/review-task-queue/spec.md).

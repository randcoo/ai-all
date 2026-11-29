# Change: PostgreSQL Final Finding publication

## Why

Nexa now produces traceable Final Findings and records human approval, but the working GitHub publisher still targets the legacy SQLite demo. The PostgreSQL Review Job/Finding lineage needs its own atomic publication path so approved findings can be posted as inline comments and `changes_requested` findings can become a GitHub Review without bypassing human approval.

## What Changes

- Add a PostgreSQL Final Finding publication module that atomically claims only `approved` findings, records durable publication Attempts, and releases or fails claims safely.
- Publish inline comments through the configured GHES GitHub App Installation or explicit Service Account connection, with pinned repository/Head/line/side and selectable `en`, `zh`, or `ko` content.
- Add deterministic idempotency markers and preflight duplicate detection so retries do not create duplicate inline comments.
- Add batch publish, single approve-and-publish, retry-failed, stale-Attempt recovery, and metadata-only status APIs for PostgreSQL Final Findings.
- Add a production GHES App client with RS256 JWT/Installation token issuance and an `env://`/`file://` Secret resolver; missing Secret references fail closed.
- Add Request changes aggregation from `changes_requested` Final Findings, including the existing self-authored PR fallback to a `COMMENT` Review.
- Update Review Job publication/review state and emit redacted Audit Events without Secret values or raw Provider output.
- Keep the legacy SQLite publisher unchanged for the old demo; no automatic approval, automatic publication, new queue service, or Kubernetes deployment is introduced.

## Capabilities

### New Capabilities

- `agent-runner/final-finding-publication`: approved-only claims, GHES inline publication, idempotency, retries, Request changes, state transitions, metadata-only API, and audit.

### Modified Capabilities

- `agent-runner/final-finding-review`: define how approved/changes_requested Final Findings enter publication and which states are terminal.
- `integrations/github-app-routing`: define the publication-facing Installation/Service Account token and API adapter contract.

## Impact

- Reuses PostgreSQL `findings`, `finding_publication_attempts`, Review Job/Repository snapshots, GitHub App routing, and existing Markdown/marker conventions.
- Adds backend publication contracts/services/routes and unit/PostgreSQL/API tests.
- Requires a configured GHES App Installation or Service Account, repository registration, and real GitHub credentials for live acceptance.
- No schema migration is expected unless implementation verifies a missing state/constraint; any gap will be covered by a tested migration.

Primary references: [Final Finding review canonical spec](../../../specs/agent-runner/final-finding-review/spec.md), [GitHub App routing canonical spec](../../../specs/integrations/github-app-routing/spec.md), and the existing legacy publication module.

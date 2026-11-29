# Change: Audit Event Query and Retention

## Why

Nexa already writes redacted Audit Events transactionally, but operators cannot investigate them through a stable API or enforce the approved 90/365-day retention policy. The baseline has the required indexes and a dedicated Retention role, so the next step is a bounded Audit module rather than ad hoc SQL in callers.

## What Changes

- Add Owner-authorized cursor-paginated Audit Event list/detail APIs with Workspace, actor, action, target, security-class, and time filters.
- Add durable CSV export requests with status, row count, and download metadata; generated files are bounded and formula-injection safe.
- Add bounded retention purge using the dedicated Retention DSN, the configured standard retention, a 365-day security default, and a redacted cleanup Audit Event.
- Add defensive response redaction and PostgreSQL integration tests for ordering, cursor stability, export, purge boundaries, and role separation.
- Document the API and operational retention command; no Secret plaintext, ciphertext, headers, or environment dumps are returned or stored.

## Capabilities

### New Capabilities

- `platform/audit-events`: investigation, export, and retention operations for append-only Audit Events.

### Modified Capabilities

- `operations/database-migrations`: add the durable Audit export table and Runtime grants through a roll-forward migration.

## Impact

- Adds a platform Audit module, router, export migration, tests, and documentation.
- Uses existing `platform.audit_events`, Settings Registry, API Key authentication, and Retention role.
- Does not change business-event taxonomy, add monthly partitioning, legal holds, SIEM streaming, or full user/membership authorization.

Primary reference: [Nexa Audit Event Design](../../../../docs/wayfinder/assets/audit-event-design.md).

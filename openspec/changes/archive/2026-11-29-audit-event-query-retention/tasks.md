# Tasks

## 1. Contracts and migration

- [x] 1.1 Define Audit query/export/purge types, filter/cursor contract, RFC 9457 errors, and CSV safety rules.
- [x] 1.2 Add a roll-forward migration for durable Audit exports and Runtime grants; verify Retention privileges remain unchanged.

## 2. Audit module

- [x] 2.1 Implement stable cursor pagination, combined filters, detail lookup, and recursive Secret redaction.
- [x] 2.2 Implement bounded CSV generation, durable export status/detail, and download responses.
- [x] 2.3 Implement bounded Retention-role purge, standard/security cutoffs, and cleanup Audit evidence.
- [x] 2.4 Add Owner-authorized `/api/platform/v1/audit-events` routes and problem handlers.

## 3. Verification and documentation

- [x] 3.1 Add PostgreSQL tests for query ordering/filters/cursors, redaction, export/download, purge boundaries, role separation, and rollback.
- [x] 3.2 Add API tests for authentication, 202 export semantics, invalid cursors, missing resources, and 503 Retention unavailable.
- [x] 3.3 Document investigation/export/purge operations and record no-Secret examples in backend docs.
- [x] 3.4 Run backend/PostgreSQL regression, schema verifier, OpenSpec strict, documentation link/fence/Secret checks, archive, commit, and push `origin/main`.

## Workflow follow-up

- Add Workspace membership authorization when the user system lands.
- Consider monthly partitioning, legal hold, and SIEM streaming only after measured Audit volume requires them.

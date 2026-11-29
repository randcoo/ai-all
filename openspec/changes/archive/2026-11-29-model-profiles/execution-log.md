# Execution Log

## 2026-11-29 — Model Profiles implementation

- Created OpenSpec proposal, capability spec, design, and tasks; strict validation passed.
- Implemented closed parameter validation, strong ETags, Workspace/Provider checks, CRUD, atomic default switching, soft delete, audit, and credential-free snapshots.
- Added metadata-only Model Profile routes and RFC 9457 error handling.
- TDD red evidence: missing Model Profile module and router.
- Validation/ETag unit tests: `11 passed`.
- PostgreSQL service tests: `3 passed`.
- HTTP contract tests: `3 passed`.
- PostgreSQL API integration test: `1 passed`.
- Fixed test filename collision and refreshed ETag after default switching in integration coverage.
- Full backend regression: `170 passed, 1 warning`.
- Updated backend README/API/testing documentation.

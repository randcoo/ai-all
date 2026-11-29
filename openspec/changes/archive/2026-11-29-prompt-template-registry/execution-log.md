# Execution Log

## 2026-11-29 — Prompt Template Registry implementation

- Created OpenSpec proposal, capability spec, design, and tasks; strict validation passed.
- Implemented closed JSON Manifest validation, typed variables, canonical checksums, single-pass rendering, strong ETags, Workspace CRUD, draft versions, atomic publish/archive, soft delete, audit, and published-only snapshots.
- Added metadata-only Prompt Template routes and RFC 9457 error handling.
- TDD red evidence: missing Prompt Template module and router.
- Manifest/rendering unit tests: `3 passed`.
- PostgreSQL service tests: `2 passed`.
- HTTP contract tests: `3 passed`.
- PostgreSQL API integration test: `1 passed`.
- Added corrective Alembic revision `0002_prompt_lifecycle` after tests exposed a published→archived trigger conflict; content remains immutable while status can transition.
- Updated baseline verifier expected revision to `0002_prompt_lifecycle`.
- Fixed JSONB status update casts, version return selection, and stale Template ETag coverage.
- Full backend regression: `179 passed, 1 warning`.
- Updated backend README/API/data-model/testing documentation.

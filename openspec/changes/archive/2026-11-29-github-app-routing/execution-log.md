# Execution Log

## 2026-11-29 — GitHub App routing implementation

- Created OpenSpec proposal, capability spec, design, and tasks; strict validation passed.
- Implemented GHES host/Secret-reference validation, raw-body HMAC-SHA256 verification, stale-SHA comparison, typed errors, and unavailable adapter defaults.
- Implemented Enterprise/App/Installation configuration, ephemeral Installation token adapter calls, Workspace bindings, primary switching, Service Account connections, and Repository registrations.
- Implemented signed webhook persistence, delivery deduplication, Workspace/repository routing, PR-state updates, stale event rejection, and redacted audit.
- Added metadata-only management routes and an unauthenticated signed webhook route.
- TDD red evidence: missing GitHub App security/module/service/router.
- Security/validation unit tests: `4 passed`.
- PostgreSQL service tests: `3 passed`.
- HTTP contract tests: `2 passed`.
- PostgreSQL API integration test: `1 passed`.
- Fixed test host isolation, row mapping, and returned-row handling found during red/green cycles.
- Full backend regression: `198 passed, 1 warning`.
- Updated backend README/API/testing documentation.

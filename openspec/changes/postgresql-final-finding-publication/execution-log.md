# Execution Log

## 2026-11-29 — PostgreSQL Final Finding publication design

- Verified no active OpenSpec change and no existing publication capability.
- Created proposal/spec/design/tasks for approved-only atomic publication, GHES identity, idempotent inline comments, retries, and Request changes fallback.
- Reviewed legacy SQLite publisher, Markdown/marker helpers, GitHub App/GHES service, PostgreSQL Finding/Attempt/Job schemas, and self-authored fallback.
- Confirmed no schema migration is required: publication Attempts and Request changes result fields already exist.
- Strict OpenSpec validation passed; committed and pushed design as `466ba95`.

## 2026-11-29 — Contracts and GHES adapter

- TDD red: publication contracts module was missing.
- Added deterministic Finding+Head+language marker, concise localized rendering with 60,000-character bound, and sanitized classified errors.
- Publication contract tests: `5 passed`.
- TDD red: GHES publication adapter module was missing.
- Added GHES-only REST adapter with primary Installation binding, explicit Service Account PAT, no silent identity fallback, redirect refusal, bounded responses, comment marker lookup, inline comments, PR metadata, and Review creation.
- GHES adapter tests: `3 passed`.

## 2026-11-29 — Atomic publication and Request changes

- TDD red: PostgreSQL publication service module was missing.
- Added approved/failed-only row-lock Claim, durable Attempt, publishing/published/failed transitions, pinned Head validation, marker preflight recovery, multilingual inline publication, retry, batch isolation, Job review-state refresh, and redacted Audit.
- Added Request changes aggregation with one stored Review, pinned Head, self-authored COMMENT fallback, and duplicate-submit protection.
- Fixed missing Attempt UUID generation identified by the first integration test.
- PostgreSQL publication tests: `11 passed`, covering success, pending gate, idempotency, marker recovery, retry, Head mismatch, concurrent Claim, stale Attempt recovery, unknown Job, Request changes marker recovery, and self-authored fallback.
- TDD red: publication router module was missing.
- Added authenticated single/batch/retry/status/Request changes routes with UUID/language validation and RFC 9457 errors.
- HTTP contract tests: `5 passed`.
- Full backend regression: `281 passed, 1 warning` (existing Starlette TestClient deprecation).
- Updated backend README/API/security/testing documentation.
- Live GHES publication remains externally blocked on a real App Installation or Service Account plus production GitHub client/Secret resolver; fake adapters verify orchestration only.

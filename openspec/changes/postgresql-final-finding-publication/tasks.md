# Tasks

## 1. Contracts and existing-code verification

- [x] 1.1 Verify PostgreSQL publication tables/statuses, GitHub App/GHES adapter seams, legacy marker/Markdown helpers, and self-authored Review fallback; add a migration only for proven gaps.
- [x] 1.2 Define publication request/result/error contracts, deterministic marker, concise multilingual rendering, and sanitized GitHub adapter errors.

## 2. Atomic Final Finding publication

- [x] 2.1 Implement approved-only row-lock claim, durable Attempt creation, version/status transition, and concurrent-claim protection.
- [x] 2.2 Implement pinned repository/PR Head validation and GHES Installation/Service Account identity resolution without silent fallback.
- [x] 2.3 Implement inline comment creation, marker preflight duplicate detection, success ID/URL persistence, and published state transition.
- [x] 2.4 Implement failed state, sanitized error persistence, explicit retry with a new Attempt, and published-state idempotency.

## 3. Batch and Request changes workflows

- [x] 3.1 Implement single approve-and-publish, batch approved publication, retry-failed, and metadata-only status operations.
- [x] 3.2 Implement Request changes aggregation, pinned Head Review creation, self-authored COMMENT fallback, and duplicate-submit protection.
- [x] 3.3 Update Review Job publication/review state and emit redacted Audit Events without tokens or raw diagnostics.

## 4. API and verification

- [x] 4.1 Add authenticated publication, retry, status, and Request changes routes with language validation and RFC 9457 errors.
- [x] 4.2 Add unit/PostgreSQL/API tests for approval gating, races, idempotency, translations, Head mismatch, adapter failures, retry, self-authored fallback, audit redaction, and no duplicate GitHub calls.
- [x] 4.3 Update backend README/API/security/testing documentation and record live-integration blockers without mocking them as acceptance.
- [ ] 4.4 Run full backend regression, OpenSpec strict validation, link/fence/secret checks, archive, commit, and push `origin/main`.

## Workflow follow-up

- Connect the production React Console to PostgreSQL Final Finding list/review/publication APIs.
- Continue Settings Console UI, audit retention, Git-source Skill Bundles, and Kubernetes deployment/Worker validation.

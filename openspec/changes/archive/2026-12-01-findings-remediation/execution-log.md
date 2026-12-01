# Execution log — Findings-Driven Remediation

## 2026-12-01 — Implementation and verification

### Schema and migration

- Added `agent_runner.remediation_runs` (Alembic revision `0008_findings_remediation`) with `uq_remediation_runs_job_id`, the partial unique index `uq_remediation_runs_active_job`, and CHECK constraints for `max_rounds = 2`, `round_count BETWEEN 0 AND 2`, valid statuses, PR-number/URL consistency, and 40-character lowercase Head formats.
- Added `agent_runner.review_jobs.automation_created BOOLEAN NOT NULL DEFAULT false`.
- Updated `app/db/verify.py` expected head to `0008_findings_remediation`; the baseline verifier now reports 49 canonical tables.

### Agent Runner backend

- `RemediationService` implements `queued → running → awaiting_review → {queued | awaiting_checks | blocked}`, `merged`, and `failed`, with `FOR UPDATE SKIP LOCKED` claim, a two-minute lease, heartbeat ownership checks, and per-run `pg_advisory_lock` guarding completion, review recording, and merge.
- `complete()` now persists the created `pr_number` and `pr_url`. This was a real defect: without it, `record_review()` could never match the remediation PR, so no run could ever advance past the first round.
- `try_merge()` re-validates the PR body marker server-side and fails closed on `remediation.merge_rejected`, so an unconfirmed merge marks the run `failed` instead of leaving it retryable.
- `ReviewQueueService.create_job()` derives `automation_created` from `is_remediation_pull_request()` (branch prefix or PR marker), closing the review loop without a client-supplied flag.
- `GhesPublicationAdapter` gained branch, commit, marked-PR, required-check, and merge operations; every branch/PR operation requires the `nexa/remediation/` prefix and marker.

### Console

- Added `RemediationRun`, `RemediationStatus`, and `FindingSummary` types plus `startRemediation`, `getRemediation`, and `listRemediation` to `AgentRunnerApi`.
- Implemented the Live client against the canonical routes and a Demo client in-memory state machine.
- Added a remediation panel with required-check validation, canonical status badges, round counter, PR link, and error rendering.

### Test fixes required by migration 0008

- `tests/postgresql/test_remediation.py` now isolates remediation runs, starts a run before claiming, and scopes the review Job PR number to the remediation PR (42).
- `test_audit_migration.py` and `test_synthesis_migration.py` no longer hardcode `0007_runtime_migration_guard`; they assert the live version is in `expected_heads()` so future revisions do not break them.
- `test_baseline.py` expects 49 tables (48 canonical plus `remediation_runs`).

### Verification evidence

- Backend unit regression: `python -m pytest tests -q --ignore=tests/postgresql` — **272 passed**.
- PostgreSQL regression against local PostgreSQL 16 (`nexa-postgres-baseline`, port 55432) with all four role URLs configured: `python -m pytest tests/postgresql -q` — **129 passed**.
- Frontend unit: `npm test` — **51 passed** (8 files), including 3 new remediation-panel tests.
- Production bundle: `npm run build` — TypeScript and Vite passed.
- Playwright with real Chromium (`CHROMIUM_PATH` pointing at the local Playwright chromium build): `nexa.spec.ts` and `settings-console.spec.ts` — **2 passed**. `postgresql-final-finding-console.spec.ts` skipped because the live-postgres environment variables were not set for that run.

### Acceptance scope and limitations

- The remediation tests use a `FakeGitHub` adapter. They verify Nexa's own state machine, guards, and markers; they do not prove real GHES branch/commit/PR/check/merge acceptance.
- Merge acceptance requires a PR whose named checks actually report `success`. Nobody ran a real end-to-end remediation against a live GHES installation in this change.
- A remediation run whose checks never reach `success` stays `awaiting_checks`; there is no timeout sweep yet. A worker would need to reap stale runs, which is a follow-up.
- Partial updates (commits without a new PR URL, or vice versa) are prevented by the `remediation_pull_request_consistency` constraint but there is no dedicated API to amend an existing remediation PR outside the round flow.

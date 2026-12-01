# Tasks

## 1. Schema and contract

- [x] 1.1 Add `remediation_runs` table, `review_jobs.automation_created` column, Alembic revision `0008_findings_remediation`, and CHECK/unique constraints.
- [x] 1.2 Update `app/db/verify.py` expected head and the baseline table count.

## 2. Agent Runner backend

- [x] 2.1 Implement `RemediationService` with queued/running/awaiting_review/awaiting_checks/blocked/merged/failed transitions.
- [x] 2.2 Extend the GitHub publication adapter with branch, commit, marked PR, required-check, and merge operations.
- [x] 2.3 Expose remediation routes behind `require_api_key` and map `RemediationError` to RFC 9457 problem JSON.
- [x] 2.4 Derive `automation_created` from the remediation PR marker inside `ReviewQueueService` so the review loop closes without a client opt-in.

## 3. Console

- [x] 3.1 Add `RemediationRun`/`FindingSummary` types and three operations to `AgentRunnerApi`.
- [x] 3.2 Implement the Live client against the canonical routes and a Demo client state machine.
- [x] 3.3 Add a remediation panel that starts runs, validates required checks, and renders canonical status, PR link, and errors.

## 4. Verification and delivery

- [x] 4.1 PostgreSQL remediation tests pass against a real migrated database.
- [x] 4.2 Backend unit, PostgreSQL, frontend unit, and production-build regressions pass.
- [x] 4.3 Playwright golden paths pass with a real Chromium.
- [x] 4.4 Archive the change and push `origin/main`.

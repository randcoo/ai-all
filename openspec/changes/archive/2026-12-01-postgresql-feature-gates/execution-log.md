# Execution Log

## 2026-11-30 — Feature Gate design

- Confirmed no active OpenSpec changes after Provider Skill materialization.
- Reviewed Settings Registry, Review Task Queue, Provider Execution, and Review Synthesis canonical specs.
- Confirmed master/Review/Synthesis flags default false and resolve Workspace → Global → default, but no PostgreSQL execution service enforces them.
- Selected current-state gate checks at Job creation, Claim, Provider startup, and Synthesis, with immutable gate metadata in Job snapshots and read/manual/Publisher recovery preserved.

## 2026-11-30 — Feature Gate implementation

- Added `feature_gates.py` over SettingsService: Global master Setting, Workspace Review/Synthesis Flag resolution, stable typed denials, fail-closed Settings errors, immutable state snapshots, and claimable Workspace filtering.
- Review Job creation now requires master + Review and stores effective gate values/sources/schema versions in `config_snapshot.execution_gates`.
- Claim filters queued Tasks to currently enabled Workspaces and locks only Task rows (`FOR UPDATE OF review_tasks SKIP LOCKED`) so concurrent Tasks from one Job remain independently claimable.
- Provider Execution re-checks master + Review before Credential/repository/Home/CLI work; denials fail the Task with sanitized code and start no Provider.
- Strong-model Synthesis requires master + Synthesis before Run creation; manual fallback requires only the master. Read/status and Publisher recovery remain available.
- Existing PostgreSQL execution tests explicitly enable gates through a shared fixture; dedicated default-deny, precedence, outage, API RFC 9457, Provider, Synthesis, and manual-boundary tests preserve default-false production behavior.
- Regression: backend `271 passed, 114 skipped`; real PostgreSQL `114 passed`; frontend `36 passed` and production build passed; OpenSpec strict valid; 14 Markdown files passed link/fence/Secret-pattern checks.
- Built and loaded image `sha256:91548186b2d58a2ef65a3b6dc85eee9c58e8e1694e46c9b32f921c3fe9e75f93` into kind. API health passed, API/Publisher/two Reviewer Pods rolled out, exactly two current Reviewers remained online with heartbeats, superseded Workers were offline, and Reviewer/Publisher logs had no gate errors. Live effective master/Review were true and Synthesis false; no Provider result was fabricated.

## 2026-12-01 — Feature Gate review remediation

- Independent review found four issues: Provider invocation needed a final gate check, Job creation/Claim had a gate-state TOCTOU, Settings outages were classified as permanent Provider failures, and Synthesis gate lookup leaked raw storage errors.
- Added a shared PostgreSQL advisory lock for master Setting and execution Flag mutations. Job creation now holds a session-level gate lock across snapshot capture and Job persistence; Claim takes the transaction-level gate lock before filtering eligible Workspaces and locking Tasks.
- Feature Gate resolution now reads and validates one consistent database snapshot. Provider re-checks immediately before `adapter.run`; `feature_gates.unavailable` is transient; Synthesis lookup failures return `503 synthesis.storage_unavailable`.
- Added regressions disabling Review during Provider preparation, transient gate outage retry, and Synthesis storage-outage mapping.
- Verification: backend `271 passed, 1 warning`; real PostgreSQL `117 passed`; frontend `36 passed`; TypeScript/Vite production build passed; OpenSpec strict valid; `git diff --check` passed. The isolated PostgreSQL test container was reprovisioned because the previous test instance was no longer running.

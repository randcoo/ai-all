# Execution Log

## 2026-11-29 — Provider Execution implementation

- Created OpenSpec proposal, capability spec, design, and tasks; strict validation passed.
- Added `issue_type` to structured Findings with backward-compatible `other` default and taxonomy-aware raw fingerprints.
- Implemented fixed Qoder and Codex adapters with minimal environments, read-only policy, process-group timeout, trusted Qoder path hook, and fail-closed Codex permission profile.
- Implemented exact Credential snapshot resolution, Prompt rendering, repository confinement, symlink rejection, Temporary Provider Home cleanup, Lease heartbeat, structured output validation, atomic raw Finding persistence, sanitized failure classification, and redacted Audit.
- Added authenticated Worker execution route with `X-API-Key` and `X-Worker-ID`; duplicate completion, Worker mismatch, unsafe paths, revoked Credentials, invalid output, and unavailable Providers fail closed.
- TDD red evidence: missing `ProviderExecutionService`, snapshot field mismatches, missing temporary Home `HOME`, and heartbeat argument order.
- Added PostgreSQL integration coverage for successful Finding persistence, revoked Credentials, invalid output, heartbeat renewal, unsafe paths, symlink escape, transient timeout/retry, duplicate completion, audit redaction, and insert-failure rollback.
- Provider adapter tests: `5 passed`.
- Worker execution API tests: `4 passed`.
- Provider Execution PostgreSQL tests: `8 passed`.
- Full backend regression: `221 passed, 1 warning` (existing Starlette TestClient deprecation).
- `compileall` and `git diff --check` passed.
- OpenSpec strict validation: change passed before archive; all 10 canonical specs passed after archive.
- Documentation link/fence/secret-pattern check: 14 Markdown files passed after archive.
- Updated backend README, API, configuration, security, testing documentation, and `.env.example`; examples contain placeholders only.
- Real Qoder/Codex/GHES execution remains externally blocked on Provider Credentials, a trusted Codex permission profile, and GHES App access; no mocked result is represented as real integration acceptance.

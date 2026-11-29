# Tasks

## 1. Contracts and schema verification

- [x] 1.1 Add migration `0004_review_synthesis_integrity` for Final Finding versions, normalized Run-scoped conflict clusters/sources, and one running Synthesis Run per Job; update metadata/verifier and test upgrade/downgrade.
- [x] 1.2 Add version-1 Synthesis input/output JSON Schema assets and matching Pydantic models.
- [x] 1.3 Extend Review Job creation with optional PR title/body persisted in `request_snapshot`; verify existing callers remain compatible.

## 2. Deterministic Synthesis core

- [x] 2.1 Implement eligibility checks, Job locking, immutable canonical input, fingerprint clusters, and SHA-256 input hashing.
- [x] 2.2 Implement prepared-repository confinement, Head SHA verification, symlink rejection, and bounded source excerpts.
- [x] 2.3 Implement Model/Prompt/Credential snapshotting and exact Credential re-check before every Provider/repair call.
- [x] 2.4 Implement all deterministic output validation rules with structured, sanitized errors.
- [x] 2.5 Implement one repair retry and three-attempt transient Provider retry with separate counters.

## 3. Strong Provider execution and persistence

- [x] 3.1 Reuse fixed Qoder/Codex adapters, Temporary Provider Home, output schema, minimal environment, timeout, and Codex fail-closed profile behavior.
- [x] 3.2 Atomically persist validated Final Findings, source Synthesis Decisions, Run output/hash, validation result, and Job state; verify rollback on insert failure.
- [x] 3.3 Implement sanitized Run failure, `partial_failed` Job transition, duplicate active-Run rejection, and metadata-only Run reads/audit.
- [x] 3.4 Implement explicit manual fallback with actor audit and unchanged raw Task Findings.

## 4. Human Final Finding workflow

- [x] 4.1 Implement metadata-only Final Finding list/read with source decisions, clusters, evidence, and Run lineage.
- [x] 4.2 Implement ETag-guarded edit/version/status/translation reset and terminal-state protection.
- [x] 4.3 Implement approved/rejected/request_changes decisions and manual Final Finding creation with explicit source links.
- [x] 4.4 Verify no Final Finding state or confidence can bypass the human approval gate or invoke GitHub publication.

## 5. API, documentation, and verification

- [x] 5.1 Add authenticated Synthesis, Run, manual fallback, and Final Finding routes with RFC 9457 errors and `If-Match` support.
- [x] 5.2 Add unit, PostgreSQL, and API tests covering success, conflicts, invalid evidence, repair/retry, rollback, manual fallback, ETags, redaction, and no GitHub side effects.
- [x] 5.3 Update backend README/API/security/testing/configuration documentation with placeholders only.
- [ ] 5.4 Run full backend regression, OpenSpec strict validation, link/fence/secret checks, record evidence, archive, commit, and push `origin/main`.

## Workflow follow-up

- Continue with PostgreSQL-backed inline publication and Request changes using approved Final Findings.
- Continue with Settings Console UI, audit retention, Git-source Skill Bundles, and Kubernetes deployment/Worker validation.

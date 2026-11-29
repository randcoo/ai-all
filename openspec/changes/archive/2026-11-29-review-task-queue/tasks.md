# Tasks

## 1. Plan and snapshot domain

- [x] 1.1 Implement Review Plan/Item validation and CRUD; verify Workspace scope, unique role/model, positive order, and published Prompt/Skill references.
- [x] 1.2 Implement atomic Job/Task snapshot creation; verify Model/Prompt/Skill/Credential snapshots, missing active Credential rollback, and later Plan edits do not mutate Tasks.
- [x] 1.3 Implement typed errors, metadata projection, and redacted audit; verify no Secret/ciphertext appears.

## 2. Distributed queue

- [x] 2.1 Implement Worker registration and one-current-Task invariant; verify busy Workers cannot claim.
- [x] 2.2 Implement `FOR UPDATE SKIP LOCKED` required-first FIFO claim and Attempt creation; verify concurrent Workers receive unique Tasks.
- [x] 2.3 Implement heartbeat validation and Lease extension; verify wrong Worker heartbeat is rejected.
- [x] 2.4 Implement Reaper/expired-Lease recovery; verify stale Worker assignment clears and retry budget applies.
- [x] 2.5 Implement complete/fail/human retry; verify transient/permanent classification, three-attempt budget, snapshot reuse, and Attempt records.
- [x] 2.6 Implement parent state derivation; verify queued/running/aggregating/partial_failed and Optional Task behavior.

## 3. HTTP adapter

- [x] 3.1 Add authenticated Plan/Job/Task/Worker queue routes; verify 400/401/404/409/503 and metadata-only output.
- [x] 3.2 Add PostgreSQL-backed API/concurrency integration tests with two Workers and expired Lease scenarios.

## 4. Documentation and verification

- [x] 4.1 Document Review Plan/Task snapshots, queue ordering, Lease/heartbeat/Reaper, retry, states, and API; verify examples contain no credentials.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `agent-runner/review-task-queue` becomes canonical.
- Continue with Qoder/Codex Provider execution and raw Task Findings.

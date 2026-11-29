# Tasks

## 1. Structured output and adapters

- [x] 1.1 Extend `FindingInput` and `review_schema.json` with `issue_type`; verify existing outputs default to `other` and raw fingerprints include taxonomy.
- [x] 1.2 Implement fixed Qoder adapter; verify argv, minimal environment, Read/Grep/Glob, path guard, model, timeout, and envelope parsing with a fake runner.
- [x] 1.3 Implement fixed Codex adapter; verify output-schema/last-message files, ephemeral session, model, read-only profile requirement, timeout, and fail-closed behavior with a fake runner.

## 2. Execution orchestration

- [x] 2.1 Implement exact Credential resolution and Temporary Provider Home lifecycle; verify revoked/expired/wrong-version failures and cleanup on every exit.
- [x] 2.2 Implement Prompt rendering, repository confinement, symlink checks, and adapter selection; verify unsafe paths and undeclared variables fail before Provider invocation.
- [x] 2.3 Implement heartbeat during execution; verify long-running fake Provider keeps the Lease alive.
- [x] 2.4 Implement atomic raw Finding persistence and queue completion; verify duplicate completion and insert failure rollback.
- [x] 2.5 Implement sanitized transient/permanent failure classification and Audit; verify no Secret, prompt, or raw stderr is persisted.

## 3. HTTP adapter

- [x] 3.1 Add authenticated Worker execution route; verify 400/401/404/409/503 and metadata-only response.
- [x] 3.2 Add PostgreSQL-backed execution integration tests with fake Qoder/Codex adapters and real encrypted Credentials.

## 4. Documentation and verification

- [x] 4.1 Document Provider execution, adapter safety, Codex profile requirement, heartbeat, raw Findings, failure classes, and API; verify examples contain placeholders only.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `agent-runner/provider-execution` becomes canonical.
- Continue with strong-model Synthesis and human Final Finding workflow.

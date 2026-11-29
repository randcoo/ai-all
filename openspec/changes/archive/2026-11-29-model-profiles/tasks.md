# Tasks

## 1. Validation and domain errors

- [x] 1.1 Implement closed model-parameter validation and typed errors; verify valid/invalid types, ranges, enums, unknown keys, and Secret/command rejection.
- [x] 1.2 Implement canonical ETag and metadata projection; verify stable hashes and no credential fields.

## 2. Persistence lifecycle

- [x] 2.1 Implement Workspace/Provider checks and create/list/get; verify scoping, disabled Provider, duplicate name, and metadata responses.
- [x] 2.2 Implement update with `If-Match`; verify 428/409 and no mutation/audit on conflict.
- [x] 2.3 Implement atomic default switching; verify previous default clears and concurrent defaults conflict.
- [x] 2.4 Implement soft delete and snapshot projection; verify deleted rows disappear, historical references remain, and snapshots are credential-free.
- [x] 2.5 Implement redacted Audit Events; verify create/update/delete/default actions contain no Secret fields.

## 3. HTTP adapter

- [x] 3.1 Add authenticated Workspace Model Profile routes; verify 401/404/400/409/428/503 and ETag headers.
- [x] 3.2 Add PostgreSQL-backed API integration tests; verify create/default/update/list/delete/snapshot behavior.

## 4. Documentation and verification

- [x] 4.1 Document Model Profile API, parameters, defaults, ETag, and snapshot boundary; verify examples contain no credentials.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `agent-runner/model-profiles` becomes canonical.
- Continue with Prompt Template and Skill Bundle registries.

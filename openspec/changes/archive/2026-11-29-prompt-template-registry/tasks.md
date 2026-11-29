# Tasks

## 1. Manifest and rendering logic

- [x] 1.1 Implement closed Manifest validation and typed variables; verify invalid shape, key, schema, version/status, variable type, and undeclared placeholder cases.
- [x] 1.2 Implement canonical checksum and single-pass rendering; verify key-order stability, content sensitivity, missing value, type mismatch, and literal placeholder behavior.
- [x] 1.3 Implement typed errors and strong ETags; verify stable hashes and RFC 9457-compatible problem data.

## 2. Persistence lifecycle

- [x] 2.1 Implement Workspace Template create/list/get and initial draft; verify scoping, duplicate key, metadata, and checksum.
- [x] 2.2 Implement next-draft creation and draft update with `If-Match`; verify version increments, 428/409, and published/archived immutability.
- [x] 2.3 Implement atomic publish/archive; verify one published version, previous version archived, timestamps, and audit.
- [x] 2.4 Add corrective Alembic migration and verifier revision update; verify published→archived succeeds while content mutation still fails.
- [x] 2.5 Implement soft delete and published-only snapshots; verify deleted/historical behavior, resolved variables, rendered hash, and no runtime values stored on the version.
- [x] 2.6 Implement redacted Audit Events; verify create/update/publish/archive/delete payloads contain no rendered runtime values.

## 3. HTTP adapter

- [x] 3.1 Add authenticated Workspace Prompt Template routes; verify 400/401/404/409/428/503 and ETag headers.
- [x] 3.2 Add PostgreSQL-backed API integration tests; verify create/draft/publish/snapshot/archive/delete behavior.

## 4. Documentation and verification

- [x] 4.1 Document Prompt Template API, manifest, variables, publication, checksum, ETag, and snapshots; verify examples contain no Secrets.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `agent-runner/prompt-templates` becomes canonical.
- Continue with Skill Bundle source verification and manifests.

# Tasks

## 1. Manifest and source verification

- [x] 1.1 Implement closed Skill Bundle Manifest validation; verify skills, tools, MCP, Provider adaptations, compatibility, and unknown/raw-flag rejection.
- [x] 1.2 Implement confined local-source verification; verify root escape, traversal, symlink, missing entry, non-regular file, and deterministic tree checksum.
- [x] 1.3 Implement canonical manifest checksum, ETags, and typed errors; verify stable hashes and problem data.

## 2. Persistence lifecycle

- [x] 2.1 Implement Workspace Bundle create/list/get with verified source and initial draft; verify scoping, duplicate key, metadata, and checksums.
- [x] 2.2 Implement next-draft creation, source re-verification, and draft update with `If-Match`; verify version increments, changed source checksum, 428/409, and immutability.
- [x] 2.3 Implement atomic publish/archive; verify one published version, previous version archived, timestamps, and audit.
- [x] 2.4 Add generic version-immutability migration and verifier revision update; verify Prompt and Skill lifecycle transitions succeed while content mutation fails.
- [x] 2.5 Implement soft delete and published-only snapshots; verify selected Qoder/Codex adaptation and no credentials/commands.
- [x] 2.6 Implement redacted Audit Events; verify create/update/publish/archive/delete payloads contain no source file contents or Secret fields.

## 3. HTTP adapter

- [x] 3.1 Add authenticated Workspace Skill Bundle routes; verify 400/401/404/409/428/503 and ETag headers.
- [x] 3.2 Add PostgreSQL-backed API integration tests; verify create/draft/publish/snapshot/archive/delete behavior.

## 4. Documentation and verification

- [x] 4.1 Document Skill Bundle API, local source root, manifest, policy, adaptations, checksums, ETag, and snapshots; verify examples contain no credentials.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `agent-runner/skill-bundles` becomes canonical.
- Continue with Git-source installation or Review Plan/Task execution.

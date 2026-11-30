# Tasks

## 1. Snapshot contract

- [x] 1.1 Add failing tests for bounded declared-entry capture, source checksum drift, atomic Job rejection, and source-mutation independence.
- [x] 1.2 Implement published-version execution snapshot capture in Review Queue Job creation without a schema migration.

## 2. Provider materialization

- [x] 2.1 Add failing unit tests for native Qoder/Codex layout, frontmatter/invocation, cleanup, tampering, traversal, duplicate, text, and size boundaries.
- [x] 2.2 Implement fail-closed Skill snapshot validation and Temporary Provider Home materialization.
- [x] 2.3 Install materialized Skills before Provider invocation and list automatic Skill names in the prompt.

## 3. Integration and delivery

- [x] 3.1 Add PostgreSQL Provider test proving the selected Skill is installed during execution and removed afterward.
- [x] 3.2 Update backend API/configuration/security documentation and test inventory.
- [x] 3.3 Run backend/PostgreSQL regression, OpenSpec strict, documentation checks, archive, commit, and push `origin/main`.

## Follow-up

- Real Qoder/Codex invocation with active Credentials and trusted Codex profile.
- Evaluate auxiliary Skill references only through a separate explicitly read-only contract.

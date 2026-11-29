# Proposal

## Why

Review Tasks need immutable, versioned instructions with deterministic variable binding. The PostgreSQL baseline already has Prompt Template tables; this change implements the accepted JSON Manifest contract, publication lifecycle, canonical checksums, optimistic concurrency, audit, and Review Task snapshots.

## What Changes

- Add Workspace Prompt Template create/list/get/soft-delete operations.
- Add versioned JSON Manifest drafts with typed variables and validated placeholders.
- Add atomic publish/archive with one published version and immutable published content.
- Add canonical SHA-256 checksums and strong ETags.
- Add single-pass variable rendering with missing/type/unknown-placeholder failures.
- Add credential-free Review Task snapshots containing manifest, checksum, resolved variables, and rendered-content hash.
- Add metadata-only HTTP routes and redacted Audit Events.
- Add a corrective Alembic migration so published→archived lifecycle transitions can update manifest status while content remains immutable.
- Do not add Skill Bundles, Provider execution, frontend UI, or YAML.

## Capabilities

### New Capabilities

- `agent-runner/prompt-templates`: Versioned Prompt Template manifests, variable binding, publication, checksums, concurrency, audit, and Task snapshots.

### Modified Capabilities

None.

## Impact

- New backend Prompt Template module, routes, and tests.
- Reuses `agent_runner.prompt_templates`, `agent_runner.prompt_template_versions`, `platform.workspaces`, and `platform.audit_events`.
- Requires `DATABASE_URL` and Alembic revision `0002_prompt_lifecycle`; no SQLite fallback or runtime cutover.
- Primary reference: [Prompt/Skill Manifest contract](../../../../docs/wayfinder/assets/prompt-skill-manifest-design.md).

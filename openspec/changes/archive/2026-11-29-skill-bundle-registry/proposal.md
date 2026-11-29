# Proposal

## Why

Review Tasks need verified Skill Bundles that express read-only tool/MCP policy and Provider adaptations without executing repository-controlled configuration. The PostgreSQL baseline already has Bundle tables; this change adds safe local-source verification, the accepted JSON Manifest contract, immutable versions, checksums, audit, and Task snapshots.

## What Changes

- Add Workspace Skill Bundle create/list/get/soft-delete operations for verified local sources.
- Confine source paths to `NEXA_SKILL_BUNDLE_ROOT`, reject traversal/absolute escape/symlinks, and verify declared `SKILL.md` entries.
- Add closed JSON Manifest validation for skills, tool/MCP allowlists, Provider adaptations, and compatibility.
- Add draft/published/archived versions with atomic publication and immutable content.
- Add canonical manifest checksums and deterministic source-tree checksums.
- Add strong ETags, redacted Audit Events, and metadata-only HTTP routes.
- Add published-only Task snapshots with the selected Provider adaptation.
- Add corrective Alembic revision `0003_version_immutability` so the shared published-version trigger supports both Prompt and Skill Bundle tables.
- Do not add Git URL installation, remote downloads, script execution, Provider execution, frontend UI, or arbitrary MCP definitions.

## Capabilities

### New Capabilities

- `agent-runner/skill-bundles`: Verified local Skill Bundle manifests, safe policy, Provider adaptations, versioning, checksums, audit, and Task snapshots.

### Modified Capabilities

None.

## Impact

- New backend Skill Bundle module, routes, and tests.
- Reuses `agent_runner.skill_bundles`, `agent_runner.skill_bundle_versions`, `platform.workspaces`, and `platform.audit_events`.
- Requires `DATABASE_URL`, `NEXA_SKILL_BUNDLE_ROOT`, and Alembic revision `0003_version_immutability`; no SQLite fallback or runtime cutover.
- Primary reference: [Prompt/Skill Manifest contract](../../../../docs/wayfinder/assets/prompt-skill-manifest-design.md).

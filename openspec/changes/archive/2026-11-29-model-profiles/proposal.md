# Proposal

## Why

Review Tasks need a stable, Workspace-scoped Provider/model configuration that does not embed User credentials or accept arbitrary executable parameters. The PostgreSQL baseline already has `agent_runner.model_profiles`; this change adds its validation, default-model lifecycle, optimistic concurrency, audit, and metadata API.

## What Changes

- Add Workspace-scoped Model Profile create/list/get/update/soft-delete operations.
- Validate Provider against the enabled Provider Catalog.
- Validate a closed parameter set for temperature, max turns, reasoning effort, and read-only tool policy.
- Enforce one default Model Profile per Workspace and Provider with atomic default switching.
- Add strong ETags and `If-Match` for update/delete/default changes.
- Add redacted Audit Events and metadata-only `/api/agent-runner/v1/model-profiles` routes.
- Add immutable snapshot references for future Review Tasks without embedding credentials.
- Do not add Provider calls, credential selection, Review execution, frontend UI, or schema migration.

## Capabilities

### New Capabilities

- `agent-runner/model-profiles`: Workspace Provider/model configuration, validated parameters, default selection, concurrency, audit, and snapshot references.

### Modified Capabilities

None.

## Impact

- New backend Model Profile module, routes, and tests.
- Reuses `agent_runner.model_profiles`, `integrations.provider_catalog`, `platform.workspaces`, `platform.users`, and `platform.audit_events`.
- Requires `DATABASE_URL`; no SQLite fallback or runtime cutover.
- Primary reference: [PostgreSQL schema design](../../../../docs/wayfinder/assets/postgresql-schema-design.md).

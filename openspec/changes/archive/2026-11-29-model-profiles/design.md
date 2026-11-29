# Design

## Context

See [proposal.md](proposal.md) and [the Model Profiles capability spec](specs/agent-runner/model-profiles/spec.md). The PostgreSQL baseline already owns the table and partial unique indexes. This change adds behavior only and keeps Provider Credentials separate.

## Goals / Non-Goals

**Goals:**

- Workspace CRUD with Provider Catalog and closed parameter validation.
- Atomic default switching, ETag concurrency, soft delete, audit, and metadata API.
- A credential-free snapshot projection for future Review Tasks.

**Non-Goals:**

- Provider calls, credential selection, Review execution, frontend UI, or schema migration.
- Arbitrary model parameters, commands, URLs, hooks, or tool configuration.

## Decisions

### 1. Closed parameter model

Allowed keys are `temperature` (number 0–2), `max_turns` (integer 1–100), `reasoning_effort` (`low|medium|high`), and `tool_policy` (`read_only`). Unknown keys and Secret/command/URL/hook fields are rejected.

Alternative considered: free-form JSONB. It would allow unsafe or unsupported Provider options and make snapshots unstable.

### 2. Atomic default switching

Transactions lock existing Workspace+Provider rows, clear `is_default`, then set the selected row. The partial unique index is the final concurrency guard. Default changes require the target Profile ETag.

### 3. Strong ETags

ETags hash canonical Profile metadata including ID, Workspace, Provider, model, parameters, default status, deletion status, and `updated_at`. Missing/stale `If-Match` maps to 428/409 before mutation.

### 4. Soft delete

Delete sets `deleted_at` and clears default status. Reads exclude deleted rows by default; historical Task foreign keys remain intact. Name uniqueness is enforced among non-deleted rows.

### 5. Snapshot projection

`snapshot(profile_id, workspace_id)` returns a validated credential-free dictionary for future Task creation. It never selects or embeds a Provider Credential.

## Risks / Trade-offs

- **Unsupported model parameters** → Closed schema and Provider smoke tests in later execution changes.
- **Default races** → Row locks plus partial unique index.
- **Historical references after delete** → Soft delete and immutable snapshot projection.
- **Metadata leakage** → No credential fields and redacted audit.

## Migration Plan

No migration is required. Deploy with `DATABASE_URL`; rollback removes routes/module while stored Profiles remain available for forward redeployment.

## Open Questions

None.

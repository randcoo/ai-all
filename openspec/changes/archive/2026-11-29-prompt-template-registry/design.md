# Design

## Context

See [proposal.md](proposal.md) and [the Prompt Templates capability spec](specs/agent-runner/prompt-templates/spec.md). The PostgreSQL baseline already provides tables, checks, partial unique indexes, and immutability triggers. This change adds behavior plus corrective migration `0002_prompt_lifecycle`, which allows published→archived status updates while preserving content immutability.

## Goals / Non-Goals

**Goals:**

- Canonical JSON Manifest validation and typed placeholders.
- Draft/published/archived lifecycle with atomic publication.
- Canonical checksums, ETags, audit, and deterministic Task snapshots.

**Non-Goals:**

- Skill Bundles, YAML, Provider execution, or frontend UI.
- Runtime variable values containing Secrets.

## Decisions

### 1. Manifest validator

Validate the closed v1 shape directly with Python/Pydantic-style checks. Variables support string/integer/number/boolean; content placeholders must be declared. Unknown fields, invalid keys, and mismatched kind/schema/version/status fail closed.

### 2. Canonical subset hashing

Manifest values contain no floating-point runtime data beyond validated numeric variables; canonical JSON uses sorted keys, UTF-8, compact separators, and `allow_nan=False`, which is JCS-equivalent for this subset. Status is excluded from the content hash.

### 3. Atomic publish

Publish locks the Template versions, archives the current published version, updates the draft to published, sets timestamps, writes Audit, and commits. The partial unique index guards concurrent publication.

### 4. Strong ETags

ETags hash Template/version IDs, Workspace, version, status, manifest, checksum, and timestamps. All lifecycle mutations require `If-Match`.

### 5. Single-pass rendering

A regex substitutes each declared placeholder once. Values are type-checked before rendering; rendered values are not re-scanned. Missing required values or leftover placeholders fail snapshot creation.

### 6. Snapshot projection

Snapshots include the published manifest, checksum, resolved variables, and rendered-content SHA-256. They do not persist runtime values into the Template version row.

## Risks / Trade-offs

- **Published content drift** → Database triggers plus immutable service methods.
- **Placeholder injection** → Single-pass literal substitution and unresolved-placeholder checks.
- **Hash canonicalization mismatch** → Closed manifest subset and deterministic tests.
- **Large runtime values** → Existing API/body limits and Task snapshot validation.

## Migration Plan

No business-table migration is required. Apply corrective Alembic revision `0002_prompt_lifecycle` before using publication/archive. Deploy with `DATABASE_URL`; rollback removes routes/module while stored versions remain forward-compatible.

## Open Questions

None.

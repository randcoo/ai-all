# Design

## Context

See [proposal.md](proposal.md) and [the Settings capability spec](specs/platform/settings-registry/spec.md). The PostgreSQL baseline already owns the required tables and role boundaries; this change adds behavior only. The current FastAPI process still uses SQLite for the existing Review demo, so Settings routes use `DATABASE_URL` explicitly and return 503 when it is absent.

## Goals / Non-Goals

**Goals:**

- One code-defined Registry shared by HTTP and future module callers.
- Deterministic Global/Workspace/default precedence and independent Feature Flag resolution.
- Typed validation, Secret rejection, ETag concurrency, transactional audit, and immutable snapshots.
- A thin HTTP adapter with RFC 9457 errors and the future role boundary.

**Non-Goals:**

- Settings Console UI or dynamic menu creation.
- Arbitrary Setting keys, user-level generic Settings, or full authentication/role management.
- Secret storage, credential encryption, or resource-specific CRUD.
- SQLite fallback, environment-variable Settings, runtime schema changes, or Review execution changes.

## Decisions

### 1. Immutable code-defined definitions

Use frozen Python dataclasses for `SettingDefinition` and `FeatureFlagDefinition`. Definitions include key/code, namespace, scope, value type, default, sensitivity, restart requirement, audit flag, read-only flag, and schema version. The Registry rejects duplicate `(key, scope)` definitions at import time.

Alternative considered: database-defined menus/keys. It complicates validation, authorization, and schema migration and violates the closed design.

### 2. Pydantic-based value validation

Use Pydantic `TypeAdapter` and small models for booleans, integers, strings, enums, objects, durations, and resource references. Duration values are non-negative integer seconds in v1. Resource references are closed objects containing `resource_type` and UUID `id`.

A recursive deny-list rejects fields named `token`, `password`, `secret`, `ciphertext`, `private_key`, or equivalent variants. Generic Settings never accept Secret material.

Alternative considered: JSON Schema only. Pydantic already provides runtime models, coercion control, and structured field errors.

### 3. Explicit inherit semantics

Workspace definitions that inherit Global use `default=None` and `inherits_global=True`. No row means “no override”; the resolver continues to Global and then the code default. The system never stores or returns the literal string `inherit`.

### 4. Deterministic precedence resolver

Resolution loads the Registry definition, optional Workspace row, and optional Global row. It validates every stored candidate against the active schema before selecting one. An incompatible higher-precedence row fails closed rather than revealing a lower-precedence value.

Feature Flags use a separate resolver and table but the same precedence order and default rules.

### 5. Strong ETags and row locks

ETags are quoted SHA-256 prefixes over canonical state: scope, Workspace ID, key/code, value, schema version, row ID, and `updated_at`. Defaults use a deterministic definition-version ETag.

Mutation transactions lock the existing row with `SELECT ... FOR UPDATE`, re-check the ETag, then update/delete and insert Audit. Missing-row creates rely on the database partial unique index; a concurrent create becomes 409. Missing `If-Match` is 428 before storage access.

Alternative considered: integer row versions. They require an extra column and do not represent default-state concurrency cleanly.

### 6. Atomic redacted audit

Each successful mutation inserts `platform.audit_events` in the same transaction. Payloads contain resource IDs, old/new non-secret values, actor, Workspace, request ID, and reason. Secret-like fields are removed before audit. Audit failure rolls back the mutation.

### 7. Thin HTTP adapter

Routes use `/api/settings/v1` and existing `X-API-Key` authentication. The current API key maps to Bootstrap Owner; module methods also accept `owner`, `admin`, or `member` so the future role boundary is tested now.

Errors are constructed centrally as RFC 9457 problem responses. The adapter does not implement precedence, validation, ETag generation, or audit.

### 8. Snapshot as a pure result

`snapshot(workspace_id, keys, flag_codes, actor)` resolves and validates requested values, then returns a JSON-compatible immutable structure containing values, sources, schema versions, ETags, resource references, and flags. Persistence belongs to Review Job creation in a later change.

## Risks / Trade-offs

- **Registry growth creates duplicate scope keys** → Immutable definitions and import-time uniqueness tests prevent ambiguity.
- **Stored values become incompatible after code deployment** → Resolution fails closed with a typed migration/reset error.
- **Concurrent first writes race** → Partial unique indexes plus IntegrityError-to-409 mapping preserve one override.
- **Audit payload leaks sensitive values** → Closed value types, recursive Secret field rejection, and redaction tests protect the boundary.
- **Settings API is unavailable before runtime cutover** → Routes return 503 without `DATABASE_URL`; existing SQLite demo remains unchanged.

## Migration Plan

No database migration is required. Deploy the Registry and routes with `DATABASE_URL` configured to the PostgreSQL Runtime role. Existing Review Jobs do not consume Settings until the Review execution change explicitly snapshots them.

Rollback removes the new routes/module; stored overrides remain intact for forward redeployment.

## Open Questions

None.

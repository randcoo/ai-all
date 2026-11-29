# Proposal

## Why

Nexa needs one typed, auditable Settings module instead of scattered environment checks or Kubernetes feature switches. The PostgreSQL baseline already provides `platform.settings` and `platform.feature_flags`; the missing behavior is a code-defined Registry, deterministic precedence, safe validation, optimistic concurrency, and a stable HTTP contract.

## What Changes

- Add a code-defined Setting and Feature Flag Registry with the initial Wayfinder key catalog.
- Add Global/Workspace/default precedence with source metadata and immutable Review Job snapshots.
- Add typed validation for boolean, integer, string, enum, object, duration, and resource-reference values.
- Reject unknown keys and schema-incompatible stored values without silent fallback.
- Add independent Feature Flag resolution and mutation with required reasons.
- Add ETag/If-Match optimistic concurrency, including 428 and 409 behavior.
- Add RFC 9457 `application/problem+json` errors.
- Persist each successful Setting/Flag mutation and Audit Event in one transaction.
- Add `/api/settings/v1` definitions, effective, global, Workspace, Feature Flag, and snapshot routes.
- Preserve the future Owner/Admin/Member authorization boundary; the current single API key acts as Bootstrap Owner.
- Do not add the Settings Console UI, arbitrary keys, Secret values, full user authentication, or new database tables.

## Capabilities

### New Capabilities

- `platform/settings-registry`: Typed Setting and Feature Flag definitions, scope precedence, validation, optimistic concurrency, snapshots, and audit behavior.

### Modified Capabilities

None.

## Impact

- New backend Settings module, Registry definitions, service, HTTP router, and tests.
- Reuses `platform.settings`, `platform.feature_flags`, `platform.audit_events`, and `platform.workspaces` from the PostgreSQL baseline.
- Requires `DATABASE_URL`; routes return 503 when PostgreSQL Runtime storage is unavailable.
- No schema migration, frontend change, Provider execution, GitHub publication, or SQLite runtime cutover is included.
- Primary reference: [Settings Resource Design](../../../../docs/wayfinder/assets/settings-resource-design.md).

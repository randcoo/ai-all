# Design: Audit Event Query and Retention

## Context

The PostgreSQL baseline already provides append-only `platform.audit_events`, composite investigation indexes, Runtime INSERT/SELECT, and Retention DELETE. Business modules write events in their own transactions. The approved Wayfinder design requires cursor queries, CSV export, and bounded retention cleanup without exposing Secrets.

## Goals / Non-Goals

**Goals**

- Stable Owner-authorized investigation and export.
- Deterministic cursor ordering and defensive redaction.
- Bounded purge with explicit standard/security cutoffs and cleanup evidence.
- Durable export metadata without a new queue service.

**Non-Goals**

- Monthly partitioning, legal hold, SIEM streaming, arbitrary query SQL, or membership administration.
- Refactoring every existing business-event writer in this change.
- Retention-role INSERT/UPDATE privileges or Runtime DELETE privileges.

## Decisions

### 1. Deep Audit service seam

`AuditService` owns filter validation, cursor encoding, redaction, CSV generation, export persistence, and purge orchestration. Routers translate HTTP/query input and never construct SQL. Business modules keep their existing transactional writers; read/export responses pass through the same recursive redaction boundary.

### 2. Stable opaque cursor

Events are ordered by `(created_at DESC, id DESC)`. The cursor is URL-safe base64 JSON containing only those two values, validated before use. Filters must remain identical between pages; the response returns the applied filters and `next_cursor`.

### 3. Durable bounded export

`POST /exports` validates the same filters, caps output at 5,000 rows, generates CSV in the request, and stores content plus metadata in `platform.audit_exports`. It returns 202 with a completed resource; callers poll status and download by ID. CSV cells are neutralized against spreadsheet formula injection. Exports are Owner-only and metadata-only until download.

### 4. Retention role boundary

Purge accepts an explicit batch size capped at 5,000. Standard events use `platform.audit.retention_days`; security events use 365 days. Deletes run through `RETENTION_DATABASE_URL`; Runtime remains unable to DELETE. A Runtime-written `audit.purged` event records cutoff, class, and deleted count after successful deletion.

### 5. Authorization and errors

The current release has API Key Owner authentication but no membership model. Therefore authenticated API Key callers are Owners; Member denial remains a later membership concern. Invalid filters/cursors return 400, missing resources 404, and missing Retention storage 503 using `application/problem+json`.

## Data Flow

```mermaid
flowchart LR
    Caller -->|API Key + filters| AuditAPI[Audit API]
    AuditAPI --> Audit[AuditService]
    Audit -->|SELECT| Runtime[(Runtime role)]
    Audit -->|CSV + metadata| Runtime
    Audit -->|bounded DELETE| Retention[(Retention role)]
    Retention -->|deleted count| Audit
    Audit -->|cleanup event| Runtime
```

## Verification

- PostgreSQL tests cover filter combinations, deterministic cursor pages, detail isolation, redaction, CSV escaping, export/download, retention cutoffs, batch caps, and cleanup audit.
- Migration tests verify export table constraints/grants and unchanged Runtime/Retention privileges.
- API tests cover RFC 9457 errors, Owner API Key requirement, 202 export semantics, and unavailable Retention DSN.

## Risks / Trade-offs

- **Large exports:** the 5,000-row cap bounds memory and storage; broader investigations use filtered exports.
- **Current Owner model:** Workspace membership authorization is deferred until the user system exists.
- **Cleanup evidence:** deletion and cleanup audit use separate role connections; a failed audit write is reported after deletion and can be retried safely.

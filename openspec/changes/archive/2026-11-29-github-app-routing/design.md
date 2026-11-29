# Design

## Context

See [proposal.md](proposal.md) and [the GitHub App routing capability spec](specs/integrations/github-app-routing/spec.md). The PostgreSQL baseline already has configuration, Installation, binding, connection, delivery, repository, and PR-state tables. This change adds behavior and adapter seams only.

## Goals / Non-Goals

**Goals:**

- One GHES Internal App configuration with Secret references.
- Installation/Workspace/repository routing, signed deduplicated webhooks, stale-SHA protection, and default-off PAT fallback.
- Metadata-only API, typed errors, and redacted audit.

**Non-Goals:**

- Public GitHub, multi-enterprise routing, raw Secret/token persistence, Review Job creation, publication, frontend UI, or real external calls without configured adapters.

## Decisions

### 1. Adapter seams

`GitHubClient` issues Installation tokens and validates PAT Secret references. `SecretResolver` resolves App private-key/webhook Secret references at runtime. Default implementations are unavailable and return 503; tests inject fakes.

### 2. No raw token cache in MVP

Installation tokens remain ephemeral and are returned only to trusted internal callers. Existing ciphertext cache columns are reserved for a later encrypted-cache change; API and Audit never expose raw tokens.

### 3. Raw-body HMAC first

The webhook route reads raw bytes, resolves the configured webhook Secret, computes HMAC-SHA256, and compares in constant time before JSON parsing. Invalid signatures create no delivery row.

### 4. Delivery transaction

A valid delivery is inserted with unique `delivery_id`; duplicate inserts return the existing status without repeating routing. Routing and PR-state updates occur in the same transaction where applicable.

### 5. Explicit Workspace routing

Installation ID resolves through active Workspace bindings. Unbound deliveries are stored as ignored. Repository registration uses the same binding and enforces access-mode consistency.

### 6. Timestamp-based stale-SHA guard

PR `updated_at` is parsed as UTC. If stored PR state has an equal/newer timestamp, the event is ignored and Head SHA is not changed. This prevents delayed synchronize events from replacing newer state.

### 7. Default-off PAT fallback

Service Account connections are explicit Workspace resources. No implicit environment token or cross-Workspace fallback is allowed. App token failure never silently switches identity.

## Risks / Trade-offs

- **Secret resolver compromise** → Secret references only in DB/API/logs; resolver is a trusted deployment adapter.
- **Webhook replay** → Unique delivery ID plus HMAC and timestamp guard.
- **Clock skew** → Use GitHub event timestamps, not local arrival time, for stale ordering.
- **Adapter unavailable** → Fail with 503 rather than using unconfigured identity.
- **Payload sensitivity** → Store GitHub event JSON only, redact Audit metadata, restrict API access.

## Migration Plan

No migration is required. Deploy with `DATABASE_URL` and configured Secret/GitHub adapters. Rollback removes routes/module while stored configuration remains forward-compatible.

## Open Questions

None.

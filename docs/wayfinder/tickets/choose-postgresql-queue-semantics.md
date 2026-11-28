---
title: "Choose PostgreSQL queue semantics for the single-Pod MVP"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

How should Review Jobs and publication work be claimed, retried, recovered, and observed in PostgreSQL while keeping the first release single Pod with two Worker threads? Decide the use of `FOR UPDATE SKIP LOCKED`, attempt limits, backoff, stale running recovery, publication claim behavior, and the minimum state needed for safe Worker resize.

## Resolution

The queue semantics are resolved as follows:

- Review Jobs use FIFO `queued_at, id` ordering and `SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1`.
- Claim atomically creates a Review Attempt, marks the Job running, sets timestamps, and increments attempt count.
- Errors are classified `transient` or `permanent`; unknown errors default to permanent.
- Transient failures retry at most three total times with 30s, 2m, and 10m backoff; permanent/exhausted failures become failed.
- Running Jobs are recovered only at process startup; no heartbeat, lease, or stale scanner is introduced.
- Publication Claim atomically moves approved Findings to publishing and creates publication Attempts.
- Publication failures require human retry and are never retried automatically.
- Retry/recovery performs a marker pre-scan to adopt an existing GitHub inline comment instead of duplicating it.
- No cancellation or priority exists in MVP.
- Observability includes queue counts, oldest queued age, Attempt history, next retry time, and sanitized errors.
- Future Works Bot notifications may prompt humans but cannot change approval/publication state automatically.

Full design: [PostgreSQL Queue Semantics for the Single-Pod MVP](../assets/postgresql-queue-semantics.md).

Architecture decision: [ADR 0002: Use a single-Pod PostgreSQL queue without leases](../../adr/0002-single-pod-postgresql-queue.md).

Topology update: [Choose Worker resize and retry controls](choose-worker-resize-and-retry-controls.md) supersedes the single-Pod/no-lease detail with two fixed Reviewer Pods and Task Leases; retry and publication rules above remain valid.

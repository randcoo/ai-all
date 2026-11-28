# ADR 0002: Use a single-Pod PostgreSQL queue without leases

Status: Superseded by ADR 0003
Date: 2026-11-28

## Supersession

The first release no longer runs Reviewers inside the API process. ADR 0003 replaces the single-Pod/no-lease decision with two fixed Reviewer Pods, PostgreSQL Task leases, heartbeats, and control-plane aggregation. FIFO Claim, bounded retry, human publication retry, and marker deduplication remain valid.

## Context

Nexa needs durable Review Job and publication queues. PostgreSQL can support multi-consumer Claim, but the first release intentionally runs one Pod with at most two Worker threads. Adding heartbeats, distributed leases, stale-job scanners, and cross-Pod recovery would add coordination complexity without improving the MVP's actual deployment model.

GitHub inline comment creation also lacks a general idempotency key, so process crashes between GitHub success and database update can otherwise create duplicate comments.

## Decision

- Use PostgreSQL `SELECT ... FOR UPDATE SKIP LOCKED` for atomic FIFO Claim.
- Create Review and publication Attempt rows in the same transaction as each Claim.
- Keep one Pod and two Worker threads; do not add leases, heartbeats, HPA, or distributed locks.
- Recover running Jobs only at process startup.
- Automatically retry only transient Review failures, at most three times, with deterministic backoff.
- Require human retry for publication failures.
- Use the hidden finding marker to deduplicate retried/recovered GitHub inline comments.
- Keep cancellation and priority out of the MVP state machine.
- Let future Works Bot notifications prompt human action without changing state automatically.

```mermaid
flowchart LR
    Queued[queued] -->|SKIP LOCKED| Running[running]
    Running -->|success| Completed[completed]
    Running -->|transient| Backoff[next_attempt_at]
    Backoff --> Queued
    Running -->|permanent / exhausted| Failed[failed]
    Approved[approved finding] -->|SKIP LOCKED| Publishing[publishing]
    Publishing -->|success + marker| Published[published]
    Publishing -->|failure| PublishFailed[failed]
    PublishFailed -->|human retry| Approved
```

## Consequences

### Positive

- Queue correctness is provided by PostgreSQL transactions and row locks.
- Attempt history is durable and auditable.
- Retry behavior is explicit and bounded.
- Publication retries avoid duplicate GitHub comments.
- The implementation stays small enough for a single Pod and two threads.

### Negative

- A hard process crash recovers only at startup, not through a distributed lease.
- Running work cannot be transparently resumed on another Pod.
- Long-running Jobs can delay recovery until process restart.
- Multi-Pod scaling requires a future design revision.

## References

- [PostgreSQL Queue Semantics for the Single-Pod MVP](../wayfinder/assets/postgresql-queue-semantics.md)
- [Choose PostgreSQL queue semantics for the single-Pod MVP](../wayfinder/tickets/choose-postgresql-queue-semantics.md)
- [Nexa PostgreSQL Schema Design](../wayfinder/assets/postgresql-schema-design.md)

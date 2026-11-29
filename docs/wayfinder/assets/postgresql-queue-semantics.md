# PostgreSQL Queue Semantics for the Single-Pod MVP

> Superseded for Worker topology by [Distributed Reviewer Worker and Aggregation Design](distributed-review-worker-design.md) and ADR 0003. FIFO Claim, Attempt history, retry budgets, startup/Lease recovery, human publication retry, and marker deduplication remain the baseline; Review Jobs are now parents of Review Tasks, and Reviewers run in two fixed Pods with Leases.

Status: historical decision asset

## 1. Design constraints

- One Kubernetes Pod, at most two Worker threads.
- PostgreSQL is the queue store.
- No distributed lease, heartbeat, HPA, or cross-Pod coordination in MVP.
- Human approval remains mandatory for publication.
- Works Bot may notify humans later, but it does not auto-approve, auto-retry, or auto-publish.

```mermaid
flowchart LR
    API[Create / Poll / Webhook] --> Queue[(review_jobs queued)]
    Queue -->|FOR UPDATE SKIP LOCKED| Worker[Worker 1 / Worker 2]
    Worker --> Attempt[review_job_attempts]
    Worker --> Done[completed or failed]
    Done -->|transient and attempts remain| Queue
    Human[Human decision] --> Approved[(findings approved)]
    Approved -->|FOR UPDATE SKIP LOCKED| Publisher[Publication Service]
    Publisher --> PAttempt[finding_publication_attempts]
    Publisher --> GitHub[GitHub inline comment]
```

## 2. Review Job Claim

### Ordering

- FIFO by `queued_at`, then `id` as a deterministic tie-breaker.
- No priority, Workspace fairness, or pre-review severity ordering.
- A Job is eligible only when `status = 'queued'` and `next_attempt_at` is null or due.

### Atomic Claim

The Queue module performs one transaction:

1. Select one eligible Job with `FOR UPDATE SKIP LOCKED LIMIT 1`.
2. Create a `review_job_attempts` row with the next attempt number.
3. Update the Job to `running`, set `started_at`, increment `attempt_count`, and clear `next_attempt_at`.
4. Return the immutable Job/configuration snapshot to the Worker.

Illustrative SQL:

```sql
WITH candidate AS (
    SELECT id
    FROM agent_runner.review_jobs
    WHERE status = 'queued'
      AND (next_attempt_at IS NULL OR next_attempt_at <= now())
    ORDER BY queued_at, id
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
UPDATE agent_runner.review_jobs AS job
SET status = 'running',
    started_at = now(),
    attempt_count = attempt_count + 1,
    next_attempt_at = NULL,
    updated_at = now()
FROM candidate
WHERE job.id = candidate.id
RETURNING job.*;
```

The Attempt insert occurs in the same transaction. A second Worker cannot claim the same row.

## 3. Attempt model

`review_job_attempts` records every execution attempt:

- `job_id`
- `attempt_number`
- `worker_profile_id`
- `status = running | succeeded | failed`
- `started_at`, `finished_at`
- `error_class`
- sanitized `error`

`review_jobs.attempt_count` is a cache for fast display and retry decisions. The Attempt rows are the authoritative history.

## 4. Failure classification and automatic retry

### Error classes

| Class | Examples | Automatic retry |
| --- | --- | --- |
| `transient` | Git network timeout, GitHub rate limit, Provider temporary 5xx, temporary filesystem failure | Yes |
| `permanent` | Invalid structured output, authentication/configuration error, permission denied, invalid repository/path | No |

Unknown errors default to `permanent` to avoid repeated cost or hidden retry loops.

### Retry policy

- Maximum automatic attempts: 3 total.
- Backoff after attempt 1: 30 seconds.
- Backoff after attempt 2: 2 minutes.
- Backoff after attempt 3: terminal `failed`.
- No jitter in the single-Pod MVP.
- A transient failure before the final attempt returns the Job to `queued` with `next_attempt_at`.
- A permanent failure or exhausted attempts sets the Job to `failed`.

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: claim
    running --> completed: success
    running --> queued: transient + attempts remain
    running --> failed: permanent or attempts exhausted
    queued --> failed: human gives up
    failed --> queued: human requeue
```

## 5. Process restart recovery

There is no heartbeat or periodic stale-job scanner.

At application startup, in one transaction:

1. Find all `running` Review Jobs.
2. Mark their open Attempt as `failed` with `error_class = transient` and a process-restart error.
3. Return Jobs to `queued` with `next_attempt_at = now()`.
4. Emit Audit Events for recovery.

This is safe because the first release runs one Pod. A hard process crash cannot leave another Pod executing the same Job.

## 6. Worker completion

On success, the Worker transaction:

1. Marks the Attempt `succeeded`.
2. Updates the Job to `completed`.
3. Saves structured result, raw output, summary, and finished timestamp.
4. Persists findings as `pending`.
5. Refreshes aggregate review status.

A Qoder result is never visible as completed until the full structured output and findings transaction commits.

## 7. Finding publication Claim

Publication is separate from Review execution.

- Only `approved` findings are eligible.
- Bulk and single-finding publication use `FOR UPDATE SKIP LOCKED`.
- Claim atomically sets `status = publishing` and creates a `finding_publication_attempts` row.
- There is no automatic retry.
- Failure sets the Finding to `failed` and records a failed publication Attempt.
- Human Retry moves it back to `approved`, then Claims it again.

```mermaid
stateDiagram-v2
    [*] --> approved: human approval
    approved --> publishing: claim
    publishing --> published: GitHub success
    publishing --> failed: GitHub failure
    failed --> approved: human retry
    publishing --> failed: process restart recovery
```

## 8. Publication crash deduplication

GitHub does not provide a general idempotency key for inline comment creation. Nexa therefore uses its hidden finding marker.

Before a retry or recovered publication POSTs a comment, the Publication module:

1. Lists existing inline comments for the PR, following pagination.
2. Searches for `<!-- nexa-agent-runner:finding:<finding-id> -->`.
3. If found, verifies path/line where possible and adopts the existing Comment ID/URL.
4. Does not issue a duplicate POST.
5. Records the Attempt as succeeded with `deduplicated = true` metadata.

Normal first-time publication does not need a pre-scan. Recovery/retry paths always perform the marker check.

## 9. Job requeue and cancellation

- There is no public automatic requeue API for failed Review Jobs in MVP.
- A controlled operator action may move `failed` back to `queued` after fixing the cause.
- There is no `cancelled` state and no user cancellation of running Jobs.
- There is no manual priority field.

These omissions keep the state machine small and avoid half-cancelled external operations.

## 10. Observability

`/admin/workers` and Job list/detail expose:

- configured/alive/idle/busy Worker counts;
- queued/running/failed Job counts;
- oldest queued Job age;
- current Attempt and Worker Profile;
- `next_attempt_at`;
- last error class and sanitized error;
- recent Attempt history;
- publication Attempt history per Finding.

Worker runtime status remains process-local. Durable execution history lives in PostgreSQL.

## 11. Deep Queue interface

HTTP handlers and Workers call a small Queue interface:

| Operation | Responsibility |
| --- | --- |
| `enqueue(job)` | Persist a queued Job and idempotency key |
| `claim_next(worker_profile)` | Atomic FIFO Claim + Attempt creation |
| `complete(job_id, result)` | Persist successful Review and findings |
| `fail(job_id, error_class, error)` | Apply retry/backoff or terminal failure |
| `recover_running()` | Startup recovery for running Jobs/Attempts |
| `claim_findings(job_id or finding_id)` | Atomic approved → publishing Claim |
| `complete_publication(finding_id, metadata)` | Persist GitHub success |
| `fail_publication(finding_id, error)` | Persist failed Attempt and Finding |
| `retry_publication(job_id)` | Human-triggered failed → approved |

Callers do not write queue SQL or implement retry policy.

## 12. Works Bot notification boundary

A future Works Bot module may consume Audit Events or queue events to notify humans about:

- failed Review Jobs;
- exhausted retries;
- failed publications;
- stale operational state;
- required approval or retry actions.

The notification module does not change Job/Finding state by itself. A human still confirms Approve, Retry, Reject, or Publish through Nexa.

## 13. Schema refinements

The PostgreSQL schema is updated with:

- `agent_runner.error_class` ENUM: `transient`, `permanent`;
- `review_jobs.next_attempt_at`;
- `review_jobs.last_error_class`;
- `review_jobs.last_error`;
- `review_job_attempts.error_class`;
- queue partial index on `(next_attempt_at NULLS FIRST, queued_at, id)` where `status = 'queued'`.

No lease, heartbeat, cancellation, priority, or distributed coordination columns are added.

## 14. Supersession and deliberate deferrals

Worker resize/drain behavior and multi-Pod leases are defined in the [distributed Reviewer design](distributed-review-worker-design.md) and supersede the single-Pod no-lease details in this asset. Queue retry and publication rules remain valid.

Remaining deferrals:

- Works Bot notification delivery and action UI.
- Job cancellation and priority.
- Automatic publication retry.

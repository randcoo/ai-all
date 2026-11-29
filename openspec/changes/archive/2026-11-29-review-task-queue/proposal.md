# Proposal

## Why

Nexa needs a distributed PostgreSQL queue that turns a Review Plan into immutable Review Tasks and lets two fixed Reviewer Pods claim work safely. The baseline already has Plan/Job/Task/Attempt tables; this change adds snapshotting, SKIP LOCKED claims, leases, heartbeats, recovery, retry, and parent-state behavior.

## What Changes

- Add Workspace Review Plan and Plan Item CRUD with required/order/role/model/prompt/skill references.
- Add Review Job creation that snapshots Plan Items into immutable Review Tasks.
- Snapshot exact Model Profile, published Prompt/Skill versions, and the Job creator's active Provider Credential without Secret values.
- Add PostgreSQL `FOR UPDATE SKIP LOCKED` required-first FIFO claims.
- Add Worker registration, one-current-Task enforcement, Lease/heartbeat, expired-Lease recovery, and durable Attempts.
- Add transient retry budget, permanent failure, human retry reset, and parent Job state derivation.
- Add metadata-only Plan/Job/Task/Worker queue APIs and redacted Audit Events.
- Do not add Qoder/Codex subprocess execution, raw Finding generation, Synthesis, publication, frontend UI, or SQLite runtime cutover.

## Capabilities

### New Capabilities

- `agent-runner/review-task-queue`: Immutable Review Plan/Job/Task snapshots, distributed claims, leases, attempts, recovery, retry, and parent state.

### Modified Capabilities

None.

## Impact

- New backend Review Queue module, routes, and concurrency tests.
- Reuses `agent_runner.review_plans`, `review_plan_items`, `review_jobs`, `review_tasks`, `review_task_attempts`, `integrations.worker_instances`, and existing Model/Prompt/Skill/Credential tables.
- Requires `DATABASE_URL`; no schema migration or Provider network calls.
- Primary references: [Review Task aggregation model](../../../../docs/wayfinder/assets/review-task-aggregation-model.md) and [distributed Reviewer design](../../../../docs/wayfinder/assets/distributed-review-worker-design.md).

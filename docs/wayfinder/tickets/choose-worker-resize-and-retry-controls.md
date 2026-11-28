---
title: "Choose Worker resize and retry controls"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-queue-semantics
---

## Question

What exact controls should Settings expose for the bounded Worker pool in the single-Pod MVP? Decide min/max thread counts, runtime resize behavior, graceful pause/drain, busy-worker handling, status display, retry/backoff controls, and the safeguards that avoid unnecessary concurrency complexity.

## Resolution

The Worker model is revised to distributed Kubernetes Reviewer Pods:

- Two fixed Reviewer Pods, one Review Task per Pod at a time; no nested containers, HPA, Scale to Zero, or runtime Resize in MVP.
- API/control plane and Reviewer Deployment are separate, share PostgreSQL, and communicate only through the database.
- Worker Pods register in `worker_instances`; `/admin/workers` aggregates global Pod status, current Task, heartbeat, and queue depth.
- Review Tasks use `FOR UPDATE SKIP LOCKED`, a 60-second Lease, 15-second heartbeat, and 60-second Reaper interval.
- Transient Task failures receive three automatic attempts with 30s/2m/10m backoff. Human Retry resets the budget to three.
- Global Pause/Resume/Drain is Owner/Admin only; Workspace Admin can retry failed Tasks in its Workspace.
- SIGTERM stops new Claims and allows the current Task to finish within a default 960-second grace period; hard exits recover through Lease expiry.
- Retry policy is a Global/Workspace Setting snapshotted by each Task.
- Multi-model results aggregate in the control plane: Task Findings → strong-model validation/re-review → Final Findings → human approval.
- Required Task failure blocks automatic completion; Optional Task failure may proceed with warning.
- Task-level raw findings and final findings retain source lineage for audit.

Full design: [Distributed Reviewer Worker and Aggregation Design](../assets/distributed-review-worker-design.md).

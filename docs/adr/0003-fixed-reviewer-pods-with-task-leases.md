# ADR 0003: Use two fixed Reviewer Pods with PostgreSQL Task leases

Status: Accepted
Date: 2026-11-28

## Context

The original Worker design executed Review Jobs as threads inside the FastAPI process. The product direction requires independently deployable Kubernetes Reviewer Workers, different models/profiles reviewing the same PR, and control-plane aggregation of their results. Running nested containers inside a container would add privileged access and operational complexity without improving Kubernetes-native scaling.

## Decision

- Deploy two fixed Reviewer Pods separately from the API/control-plane Deployment.
- Process one Review Task per Pod at a time.
- Store Review Jobs, Review Tasks, Task Findings, Synthesis Runs, Final Findings, and Worker instances in PostgreSQL.
- Claim Tasks with `SELECT ... FOR UPDATE SKIP LOCKED`.
- Use a 60-second Task Lease, 15-second Worker heartbeat, and 60-second Reaper interval.
- Allow three automatic transient attempts; human Task retry resets the budget to three.
- Persist Worker/Pod status in `worker_instances` and expose a global `/admin/workers` view.
- Aggregate raw Task Findings in the control plane, then use a strong model to validate, merge, rewrite, reject, or re-review them.
- Present only Final Findings for human approval and publication.
- Keep HPA, Scale to Zero, dynamic replica management, and nested containers out of MVP.

```mermaid
flowchart LR
    Job[Review Job] --> Tasks[Review Tasks]
    Tasks --> Queue[(PostgreSQL Queue)]
    Queue --> W1[Reviewer Pod 1]
    Queue --> W2[Reviewer Pod 2]
    W1 --> Raw[Task Findings]
    W2 --> Raw
    Raw --> Synthesis[Strong-model Validation]
    Synthesis --> Final[Final Findings]
    Final --> Human[Human Approval]
```

## Consequences

### Positive

- Reviewer capacity and failure domains are independent from the API.
- Different models/profiles can review the same PR concurrently.
- PostgreSQL leases prevent normal concurrent execution and recover crashed Pods.
- Raw model output remains auditable while humans see a consolidated result.
- No privileged nested container runtime is required.

### Negative

- Requires Worker registration, heartbeat, Lease, and Reaper behavior.
- At-least-once execution may repeat model cost after a crash.
- Fixed replicas require manual Deployment changes for future capacity increases.
- Aggregation and Synthesis add another Provider execution and failure mode.

## References

- [Distributed Reviewer Worker and Aggregation Design](../wayfinder/assets/distributed-review-worker-design.md)
- [Choose Worker resize and retry controls](../wayfinder/tickets/choose-worker-resize-and-retry-controls.md)
- [Choose Review Task and aggregation data model](../wayfinder/tickets/choose-review-task-and-aggregation-model.md)
- [Choose strong-model synthesis and validation contract](../wayfinder/tickets/choose-strong-model-synthesis-contract.md)

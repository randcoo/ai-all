# Distributed Reviewer Worker and Aggregation Design

Status: proposed Wayfinder resolution asset
Scope: fixed Reviewer Pod topology, PostgreSQL task queue, leases, retries, controls, observability, and multi-model aggregation boundary

## 1. Topology

The first release uses two independent Kubernetes Reviewer Pods. Containers do not spawn nested containers.

```mermaid
flowchart TB
    subgraph Control[Control Plane]
        API[Nexa API / Console]
        Poller[GitHub Poller / Webhook]
        Coordinator[Aggregation Coordinator]
    end
    subgraph Review[Reviewer Deployment]
        W1[Reviewer Pod 1]
        W2[Reviewer Pod 2]
    end
    DB[(ai_factory PostgreSQL)]
    API --> DB
    Poller --> DB
    W1 -->|claim task| DB
    W2 -->|claim task| DB
    W1 -->|heartbeat / result| DB
    W2 -->|heartbeat / result| DB
    Coordinator -->|read task findings / write final| DB
```

- API Deployment: UI, webhook/polling, settings, human decisions, publication, aggregation coordinator.
- Reviewer Deployment: fixed `replicas: 2`, one Review Task per Pod at a time.
- Both Deployments use the same image with different commands and share PostgreSQL.
- No Docker-in-Docker, privileged nested containers, HPA, or Scale to Zero in MVP.

## 2. Domain hierarchy

```mermaid
flowchart LR
    Job[Review Job] -->|contains| T1[Review Task: Security]
    Job -->|contains| T2[Review Task: Correctness]
    Job -->|contains| T3[Review Task: Tests]
    T1 --> F1[Task Findings]
    T2 --> F2[Task Findings]
    T3 --> F3[Task Findings]
    F1 --> Synthesis[Synthesis / Validation Run]
    F2 --> Synthesis
    F3 --> Synthesis
    Synthesis --> Final[Final Findings]
    Final --> Human[Human Review]
```

- **Review Job**: parent request for one PR/head and the final human-review unit.
- **Review Task**: one specialized execution using a Worker Profile, Provider, Model, Prompt, and Skill Bundle.
- **Task Finding**: raw opinion from one Task, retained for audit.
- **Synthesis Run**: strong-model validation and re-review over all Task Findings.
- **Final Finding**: merged, accepted, rewritten, or rejected output presented to humans.

## 3. Reviewer Pod behavior

Each Reviewer Pod:

1. Registers a `worker_instances` row with Pod identity and version.
2. Claims one eligible Review Task using PostgreSQL `FOR UPDATE SKIP LOCKED`.
3. Acquires a 60-second lease and starts a 15-second heartbeat.
4. Resolves Provider Credential and User Tool Preference from the Task snapshot.
5. Prepares a job-scoped temporary workspace and Skill Bundle.
6. Runs Qoder/Codex read-only Review.
7. Saves Task result and Task Findings in one transaction.
8. Marks the Task completed and releases the lease.
9. Returns to idle and claims the next Task.

Pods are stateless. Skill Bundles and repository clones are job-scoped and removed after execution.

## 4. Queue and lease semantics

### Claim

A Task is eligible when:

- `status = 'queued'`;
- `next_attempt_at` is null or due;
- its parent Review Job is active;
- the Worker is not paused.

Claim transaction:

1. Select one Task with `FOR UPDATE SKIP LOCKED LIMIT 1`.
2. Create a `review_task_attempts` row.
3. Set `status=running`, `worker_id`, `lease_expires_at`, `started_at`, and increment attempt count.
4. Return the Task snapshot.

### Heartbeat and recovery

- Heartbeat interval: 15 seconds.
- Lease TTL: 60 seconds.
- Reaper interval: 60 seconds.
- Reaper marks expired running Tasks for recovery and closes the stale Attempt.
- Recovery returns the Task to `queued` according to retry policy.
- Execution is at-least-once; Task output is persisted transactionally.
- Publication remains marker-deduplicated.

### Retry

- Errors are `transient` or `permanent`; unknown defaults to permanent.
- New Tasks start with `auto_retry_remaining=3`.
- Transient failure decrements the remaining budget and schedules 30s/2m/10m backoff.
- Permanent or exhausted failure becomes terminal failed.
- Human Retry resets `auto_retry_remaining=3` and requeues the Task.
- Retry policy is snapshotted from Global/Workspace Settings when the Task is created.

## 5. Pool controls

The first release fixes the Reviewer Deployment at two replicas.

| Control | Behavior | Role |
| --- | --- | --- |
| Pause | Stop claiming new Tasks; running Tasks finish | Owner/Admin |
| Resume | Resume claiming | Owner/Admin |
| Drain | Stop claiming permanently for shutdown | Owner/Admin |
| Retry Task | Reset retry budget to 3 and requeue | Workspace Admin/Owner |
| Resize | Not exposed in MVP | K8s configuration later |
| HPA / Scale to Zero | Out of scope | Future |

Settings shows desired/current replicas, online Workers, queue length, and Pool state. It does not call the Kubernetes API.

## 6. Shutdown

On SIGTERM:

1. Stop claiming new Tasks.
2. Continue heartbeat for the running Task.
3. Finish the current Task within `terminationGracePeriodSeconds`.
4. Default grace is 960 seconds, covering the 900-second command timeout.
5. If the Pod is hard-killed, the Lease expires and another Pod recovers the Task.

No thread-level force cancellation or nested process supervisor is introduced.

## 7. Observability

`worker_instances` persists:

- Worker/Pod ID;
- Pod name;
- Worker Profile;
- image/version;
- status `starting/online/busy/draining/offline`;
- current Task;
- last heartbeat;
- started/stopped timestamps.

`/admin/workers` returns a global view across both Pods plus queue counts and oldest queued Task age. Runtime status is no longer process-local.

## 8. Aggregation coordinator

The coordinator runs in the control plane, not in a Reviewer Pod.

Trigger conditions:

- all Required Tasks are completed;
- Optional Tasks are completed or explicitly failed/skipped;
- no Synthesis Run is active for the Job.

Coordinator steps:

1. Load all Task Findings and Task summaries.
2. Build an immutable synthesis input snapshot.
3. Resolve the configured strong Provider/Model Credential.
4. Run validation and re-review.
5. Validate the synthesis output Schema.
6. Persist a Synthesis Run and Final Findings transactionally.
7. Record source Task/Provider/Model lineage.
8. Move the Job to `completed` or `partial_failed`.

## 9. Strong-model validation pipeline

The strong model receives:

- PR metadata and diff summary;
- each Task's Provider/Model/Profile;
- raw Task Findings with stable IDs and issue types;
- relevant source excerpts;
- required output Schema.

The strong model returns decisions for each input Finding:

- `accepted`;
- `merged`;
- `rewritten`;
- `rejected`;
- `needs_human_review`.

It may add new Final Findings, but each must include evidence and source references. Final Findings remain `pending` until human approval.

## 10. Failure policy

| Situation | Parent Job result |
| --- | --- |
| All Required Tasks complete and synthesis succeeds | `completed` |
| Required Task fails permanently | `partial_failed`, no automatic final publication |
| Optional Task fails | Synthesis proceeds with warning |
| Synthesis output invalid after repair | Synthesis fails; Job `partial_failed`, raw Task results retained |
| Synthesis transient failure | One repair for invalid output and three Provider attempts, per the [Synthesis contract](synthesis-contract-design.md) |
| Human rejects Final Finding | Finding rejected; other findings unaffected |

No Task or Synthesis failure auto-publishes comments.

## 11. API surface

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/admin/workers` | Global Worker/Pod and queue status |
| `POST` | `/admin/workers/pause` | Pause new Task claims |
| `POST` | `/admin/workers/resume` | Resume claims |
| `POST` | `/admin/workers/drain` | Drain for shutdown |
| `POST` | `/admin/jobs/{job_id}/tasks/{task_id}/retry` | Human retry with three attempts |
| `GET` | `/admin/jobs/{job_id}/tasks` | List Task status and raw results |
| `GET` | `/admin/jobs/{job_id}/synthesis` | Synthesis status and lineage |
| `GET` | `/admin/jobs/{job_id}` | Final Findings for human review |

All controls emit Audit Events. Pool controls are Owner/Admin only; Task retry is Workspace-scoped.

## 12. Security and isolation

- Each Task uses a fresh temporary repository workspace.
- Provider Credentials are resolved from the Task snapshot and never logged.
- Qoder/Codex retain read-only tool restrictions.
- Skill Bundles are verified and extracted inside the Task workspace.
- Reviewer Pods need no nested container runtime or privileged mode.
- PostgreSQL leases prevent concurrent execution of the same Task under normal operation.
- At-least-once recovery may repeat model cost, but cannot duplicate published comments because publication is separate and marker-deduplicated.

## 13. Deliberate deferrals

- Exact Review Task/aggregation table DDL and status transitions.
- Exact Synthesis input/output Schema and conflict resolution rules.
- Exact strong-model Provider selection and retry policy.
- UI for comparing raw Task Findings with Final Findings.
- HPA, Scale to Zero, and dynamic replica management.

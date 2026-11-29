# Change: Kubernetes Workload Deployment

## Why

The repository still ships a legacy SQLite single-Deployment manifest with in-process Workers and elevated `SYS_ADMIN`. Nexa now has PostgreSQL Migrator/Runtime/Retention roles, a fixed two-Reviewer queue, Provider execution, publication recovery, and a production Console image, but no Kubernetes manifests or long-running workload commands for that topology.

## What Changes

- Add long-running Reviewer and Publisher commands with graceful SIGTERM, PostgreSQL worker registration/heartbeat, bounded idle polling, and stale publication recovery.
- Replace the legacy manifest with separate Migration Job, API Deployment, fixed two-Replica Reviewer Deployment, and Publisher Deployment using the same non-root image.
- Inject Runtime, Migrator, and Retention DSNs plus KEK/API settings from Kubernetes Secrets; application Pods never receive Migrator credentials or DDL authority.
- Remove SQLite PVC, in-process Worker/Poller startup, `SYS_ADMIN`, and unconfined seccomp from the application workload.
- Add health/readiness probes, resource requests/limits, termination grace, fixed image policy, and migration-before-rollout hook annotations.
- Validate on the local two-node kind cluster with real PostgreSQL and record Provider/GHES execution blockers separately from infrastructure acceptance.

## Capabilities

### New Capabilities

- `operations/kubernetes-workloads`: reproducible Migration/API/Reviewer/Publisher topology and workload commands.

### Modified Capabilities

- `operations/database-migrations`: Kubernetes executes the existing advisory-locked Alembic Job before application rollout.

## Impact

- Rewrites `k8s/k8s.yaml` and `k8s/secret.example.yaml`; extends the backend with workload entry points and tests.
- Uses the existing Docker image, PostgreSQL roles, queue/lease APIs, Provider execution, and publication recovery.
- Does not add HPA, nested containers, Kubernetes API access from Settings, or a new database.

Primary references: [Migration design](../../../docs/wayfinder/assets/postgresql-migration-design.md) and [Reviewer topology](../../../docs/wayfinder/assets/distributed-review-worker-design.md).

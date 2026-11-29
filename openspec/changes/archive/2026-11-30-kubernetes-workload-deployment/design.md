# Design: Kubernetes Workload Deployment

## Context

The FastAPI process currently starts legacy SQLite Workers and polling during lifespan. PostgreSQL Review Queue and Provider Execution expose service methods but no Pod command. The existing manifest predates the role-separated database and fixed Reviewer topology.

## Goals / Non-Goals

**Goals**

- Reproducible role-separated workloads on kind/Kubernetes.
- Migration success before API/Reviewer rollout.
- Two fixed Reviewer Pods with one Task each and PostgreSQL leases.
- Non-root, least-privilege containers with no nested container runtime.

**Non-Goals**

- HPA, dynamic resizing, Kubernetes API access from Settings, or Provider credential installation.
- Claiming real Provider/GHES acceptance when credentials or repository access are unavailable.

## Decisions

### 1. Workload commands

The image gains `python -m app.modules.agent_runner.reviewer_runner` and `python -m app.modules.agent_runner.publisher_runner`. Reviewer registers with Pod identity, polls/claims only when execution is enabled, invokes the existing Provider execution service, and heartbeats through the service. Publisher periodically recovers stale publication Attempts. Both handle SIGTERM and dispose database engines.

### 2. Migration ordering

A dedicated Job runs `alembic upgrade head` with `MIGRATOR_DATABASE_URL`. Helm pre-install/pre-upgrade hook annotations and `backoffLimit: 0` make failure visible. API/Reviewer manifests document that migration must complete first; application startup performs no DDL.

### 3. Secret and role separation

`nexa-secrets` contains separate Runtime/Migrator/Retention DSNs, API Key, and KEK. Only the Migration Job receives Migrator DSN; only Publisher/Audit purge-capable control jobs receive Retention DSN. Reviewer/API receive Runtime only. Secret values are never logged.

### 4. Reviewer execution boundary

Reviewer uses the existing queue claim and Provider execution contracts. Repository preparation uses the Task/Job snapshot and configured GitHub App Installation token or explicit public-repository token, with fixed argv and exact Head verification. If repository/provider prerequisites are missing, the Task fails through the existing classified failure path; infrastructure health is still reported honestly.

### 5. Publisher boundary

Publisher does not bypass human approval. It only recovers stale `publishing` Attempts; approved Findings are published through existing Owner-authorized API operations.

### 6. Security and lifecycle

All Pods run as UID/GID 10001 with dropped capabilities, `RuntimeDefault` seccomp, no service-account token, read-only root filesystem, and writable `emptyDir` work roots. API has HTTP health probes; Reviewer/Publisher use process supervision and 960-second termination grace for Provider calls.

## Verification

- Unit tests for runner registration, disabled-claim mode, SIGTERM, and publisher recovery invocation.
- Manifest tests parse YAML and assert fixed replicas, commands, Secret references, non-root security, and absence of SQLite/SYS_ADMIN.
- Local kind acceptance: migration Job completes, API health passes, exactly two Reviewers register/heartbeat, Publisher stays healthy, and Runtime cannot perform DDL.
- Real Provider execution remains a separate acceptance gate requiring active Credentials, trusted Codex profile, and reachable GHES/repository credentials.

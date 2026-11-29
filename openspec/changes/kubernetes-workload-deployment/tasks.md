# Tasks

## 1. Workload commands

- [x] 1.1 Implement Reviewer registration, bounded claim/idle loop, heartbeat, execution-enable gate, SIGTERM cleanup, and classified failure handling.
- [x] 1.2 Implement Publisher stale-Attempt recovery loop with graceful shutdown and no approval bypass.
- [x] 1.3 Add unit tests for runner lifecycle, disabled claims, heartbeat, SIGTERM, and recovery invocation.

## 2. Kubernetes manifests

- [x] 2.1 Replace legacy SQLite manifest with Migration Job, API, two Reviewer Replicas, Publisher, Services, and Secret examples.
- [x] 2.2 Enforce non-root security, dropped capabilities, RuntimeDefault seccomp, read-only root, writable work roots, probes, resources, and termination grace.
- [x] 2.3 Add manifest tests for commands, replica counts, Secret/role separation, probes, and absence of SQLite/SYS_ADMIN.

## 3. Verification and delivery

- [x] 3.1 Build/load the image into local kind, apply the manifests, and verify Migration/API/two Reviewers/Publisher with real PostgreSQL.
- [x] 3.2 Run backend regression, manifest validation, OpenSpec strict, documentation link/fence/Secret checks, and record Provider/GHES acceptance blockers.
- [ ] 3.3 Archive, commit, and push `origin/main`.

## Workflow follow-up

- Add signed release provenance and image digest pinning before production rollout.
- Add repository/skill materialization and real Provider acceptance once GHES App access and Provider Credentials are available.

# Execution Log

## 2026-11-30 — Kubernetes workload design

- Confirmed the local kind cluster has one control-plane and one worker node, both Ready.
- Reviewed the legacy SQLite manifest and current PostgreSQL Reviewer/Publication service interfaces.
- Created proposal/design/spec/tasks for separate Migration/API/Reviewer/Publisher workloads, non-root security, Secret role separation, and honest infrastructure acceptance.
- Deferred HPA, dynamic resizing, Settings-driven Kubernetes control, and real Provider/GHES acceptance.

## 2026-11-30 — Workload implementation and kind acceptance

- Added `reviewer_runner` and `publisher_runner`. Reviewer registers by Pod name, supports idle heartbeat/disabled execution, claims one Task, prepares the exact PR Head in a temporary workspace, invokes Provider Execution, classifies failures, reaps stale idle Workers, and stops its Worker row on SIGTERM. Publisher invokes `recover_stale("publisher", older_than_seconds=900)` every 60 seconds without changing approval state.
- Added repository preparation with fixed Git argv, isolated environment, no ambient SSH agent/proxy, disabled redirects/hooks/credential helpers/file/ext protocols, process-group timeout cleanup, and exact Head SHA verification.
- PostgreSQL lifespan no longer initializes SQLite or starts legacy Worker/Poller when `DATABASE_URL` is configured.
- Added migration `0007_runtime_migration_guard`: Runtime receives SELECT only on `public.alembic_version`; API/Reviewer/Publisher init containers compare it with the image head before starting.
- Replaced `k8s/k8s.yaml` with Migration Job, API Service/Deployment, two Reviewer Replicas, and Publisher. All containers are UID/GID 10001, non-root, read-only root, drop ALL capabilities, use RuntimeDefault seccomp, and do not mount ServiceAccount Tokens. API has a writable Skill Bundle emptyDir; Reviewer has a writable work-root emptyDir.
- Verification: backend `252 passed, 98 skipped`; real PostgreSQL `98 passed`; frontend `36 passed`; OpenSpec strict valid; schema verifier valid at `0007_runtime_migration_guard` with 48 tables/23 enums/113 indexes; 10 Markdown files passed link/fence/Secret-pattern checks.
- Local kind used the real host PostgreSQL at the kind gateway because the pre-existing cluster PostgreSQL Service was unreachable from Nexa Pods. Migration Job completed, API `/healthz` returned `{"status":"ok"}`, Reviewer Deployment was `2/2`, PostgreSQL contained exactly two online Workers with recent heartbeats and null current Task, Publisher was Running, and Runtime had no `public` CREATE privilege.
- Reviewer execution remained disabled for infrastructure acceptance. Real Provider/GHES acceptance is still blocked by active Provider Credentials, reachable GHES App Installation/private key or Service Account credentials, and an Operator-managed trusted Codex permission profile. No mocked Provider or GitHub result was counted as acceptance.
- Final image `sha256:b6ed22b9cbcb53fbbecf2e72c8dcb6cfd7b818f03cb731feacd5b40fd495adf3` was loaded into kind and rolled out. After stale-Worker reaping, exactly two current Reviewer rows remained online with recent heartbeats and null current Task; two superseded rows were offline. Frontend production build passed after correcting generated `dist` ownership.

## 2026-11-30 — Independent review remediation

- Fixed Publisher stale recovery to audit as a service actor with no user FK; PostgreSQL regression verifies recovery and retry still work.
- Bound GHES Git credentials to the Repository's exact App Installation, Workspace primary active binding, and Enterprise. Added Operator host allowlist for internal GHES and proved cross-Enterprise/mismatched Installation and unapproved host fail before Git/token use.
- Reviewer now reaps expired Task leases before registration and each claim; same-Pod restart after recovery is covered. Idle heartbeat atomically restores an offline idle Worker to online.
- SIGTERM now propagates to Git and Provider subprocess groups, with graceful termination and bounded kill escalation.
- Split Migration into `k8s/migration.yaml`; Runbook requires apply + wait for Complete before applying `k8s/k8s.yaml`. Init-container head checks remain defense in depth.
- Remediation verification: backend `254 passed, 100 skipped`; real PostgreSQL `100 passed`; final image `sha256:0b3d3efa1c83f287b50811561fa39a1842465016d584fc4647e2a987924479d3` completed ordered Migration and all kind rollouts; Publisher logged no recovery error.

---
title: "Confirm PostgreSQL, Settings, and Worker direction"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by: []
---

## Question

What product, data, provider, security, GitHub, worker, and rollout decisions must be fixed before detailed design of the PostgreSQL data layer and Agent Runner Settings menu?

## Resolution

The following direction is confirmed:

- The current destination is an implementation-ready design, not immediate implementation.
- PostgreSQL is the canonical backend database, named `ai_factory`. SQLite remains only for zero-config Demo/offline development and tests; there is no runtime database switch.
- Use SQLAlchemy 2 Core, a synchronous Engine, `psycopg 3`, and Alembic. Keep the current synchronous FastAPI and Worker architecture.
- Settings use global defaults, Workspace overrides, and Review Job snapshots.
- Qoder remains the default Provider; Codex is an optional CLI Provider. Provider and Model Profile are separate concepts.
- Provider credentials are owned by individual Users and stored as write-only encrypted references.
- Workspace roles are Owner, Admin, and Member, but the full user system is deferred. The first version provides only Bootstrap Owner/single-admin operation while reserving `user_id`, `workspace_id`, and ownership fields.
- Use application-level Envelope Encryption for Provider credentials. Ciphertext and key version live in PostgreSQL; the master key is injected through one deployment Secret.
- Review Jobs snapshot the credential owner and Provider Credential reference. Workers do not switch credentials at runtime.
- GitHub App Installation is the primary multi-user GitHub integration. Webhooks are primary; GitHub CLI polling is optional supplemental/manual synchronization.
- GitHub App scope is repository Contents read and Pull Requests read/write, with installation and PR-related webhook events.
- Business feature switches live in database Settings. Database connection, replica count, and master-secret injection remain deployment configuration.
- Agent Runner Settings contains Overview, GitHub Connections, Providers & Models, Prompt Templates, Skill Bundles, Workers, and Workspaces & Repositories. Platform Settings contains Users & Access, Feature Flags, and Audit Log.
- Prompt Templates are versioned with draft/published/archived states. Review Jobs snapshot the published template version and may carry a one-off custom override.
- Skill Bundles are versioned, provider-neutral manifests installed from commit-pinned Git URLs or local development directories. Installation validates schema and paths and does not execute arbitrary hooks.
- Workers remain bounded execution slots. The first version is single Pod with two threads and simple atomic queue claiming; multi-Pod HPA, distributed leases, and complex coordination are out of scope for MVP.
- PostgreSQL queue correctness may use `SELECT ... FOR UPDATE SKIP LOCKED`, but the design should avoid unnecessary concurrency machinery.
- SQLite data is migrated once into PostgreSQL through an Alembic baseline plus an importer. Original IDs, relationships, and timestamps are preserved; running Jobs become queued and publishing Findings become failed.
- Cutover uses a SQLite backup, local maintenance window, import verification, `DATABASE_URL` switch, and a read-only SQLite rollback snapshot.
- A blank system provides a first-run Setup Wizard and keeps core Review disabled until Provider and GitHub configuration are complete.
- Shared `ai_factory` tables use explicit `workspace_id` and foreign keys. Database RLS is deferred.
- A lightweight audit event table is part of the first version and never records Secret plaintext.

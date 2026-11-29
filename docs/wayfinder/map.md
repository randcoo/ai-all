---
title: "Nexa PostgreSQL and Agent Runner Settings Map"
label: wayfinder:map
status: closed
---

## Destination

Produce an implementation-ready design for the `ai_factory` PostgreSQL greenfield data layer and Agent Runner Settings: GitHub App/Webhook, per-user Provider credentials, Qoder/Codex models, versioned Prompt Templates and Skill Bundles, two fixed distributed Reviewer Pods, multi-model Review Tasks, strong-model synthesis, and human-approved Final Findings. Full multi-user authentication and role management are deferred while their schema boundaries are preserved.

## Notes

- Domain: Nexa Agent Runner and shared platform configuration.
- Consult `domain-modeling` and `codebase-design` for every design session.
- Run `openspec-check` before any later implementation work.
- Use `research` for GitHub App, Codex CLI, cryptography, SQLAlchemy, and Alembic facts.
- Keep two fixed Reviewer Pods, one Review Task per Pod, with PostgreSQL Leases and control-plane aggregation; avoid nested containers, HPA, and distributed coordination beyond Task leasing.
- Business feature switches belong in database Settings, not Kubernetes manifests.
- Secrets are write-only references; no plaintext in API responses, logs, or tickets.
- The full user system is lower priority than data, Settings, Provider, GitHub, Prompt, Skill, and Worker design.

## Decisions so far

- [Confirm PostgreSQL, Settings, and Worker direction](tickets/confirm-postgresql-settings-and-worker-direction.md): PostgreSQL `ai_factory` is canonical and greenfield; Settings scope, Provider ownership, GitHub App, encrypted per-user credentials, versioned prompts/skills, bounded workers, and no SQLite data import are fixed. The original in-process Worker detail is superseded by the distributed Reviewer decision below.
- [Choose PostgreSQL schema and ownership boundaries](tickets/choose-postgresql-schema-and-ownership.md): A PostgreSQL-native three-schema model with UUID/ENUM/JSONB/timestamptz, relational history, Workspace ownership, immutable snapshots, partial/GIN indexes, and no SQLite import is fixed.
- [Choose Settings resource and precedence model](tickets/choose-settings-resource-model.md): A global Registry-driven Settings module, explicit Global/Workspace precedence, independent Feature Flags, dedicated encrypted Credential resources, optimistic API contract, menu control, and managed gh CLI runtime is fixed.
- [Choose managed gh CLI installation state machine and API](tickets/choose-managed-gh-cli-installation.md): A shared verified binary pool with per-user preferences, bounded Installation states, official-release-only updates, atomic activation, audit logs, retention, and rollback is fixed.
- [Choose PostgreSQL queue semantics for the single-Pod MVP](tickets/choose-postgresql-queue-semantics.md): FIFO SKIP LOCKED Claim, durable Attempts, bounded transient retry, startup recovery, human publication retry, marker deduplication, and no leases are fixed. Lease behavior is superseded by the distributed Reviewer decision below; retry and publication rules remain valid.
- [Choose Worker resize and retry controls](tickets/choose-worker-resize-and-retry-controls.md): Two fixed distributed Reviewer Pods, one Task per Pod, persistent Worker status, Lease/heartbeat recovery, three-attempt human retry, Pause/Resume/Drain, and control-plane multi-model aggregation are fixed.
- [Choose Review Task and aggregation data model](tickets/choose-review-task-and-aggregation-model.md): Review Plans snapshot into immutable Tasks; raw and Final Findings are separate; issue taxonomy, fingerprint clustering, source lineage, Synthesis runs, and parent state transitions are fixed without SQLite import.
- [Prototype multi-reviewer result comparison](tickets/prototype-multi-reviewer-result-comparison.md): The existing Review page stays primary; an optional Evidence Matrix with horizontal icon-based Review Lineage is the selected comparison design.
- [Prototype Settings navigation and first-run wizard](tickets/prototype-settings-navigation-and-setup-wizard.md): Global Settings v3 is final: persistent secondary module navigation, uniform full-width list cards, complete CRUD/enable/delete actions, accessible modal editing, and light/dark themes.
- [Choose audit event taxonomy and retention](tickets/choose-audit-event-taxonomy.md): Append-only redacted Audit Events cover configuration, credentials, GitHub, Workers, Review/publication, and migrations with 90/365-day retention and cursor-based query/export APIs.
- [Research GitHub App installation and webhook operations](tickets/research-github-app-installation-and-webhooks.md): Installation tokens, minimum permissions, lifecycle events, HMAC verification, delivery deduplication, Workspace routing, and CLI supplemental behavior are documented.
- [Choose GitHub App routing and CLI fallback](tickets/choose-github-app-routing-and-cli-fallback.md): A single configurable GHES instance supports Internal App mode, explicit Workspace/repository binding, signed webhook routing, stale-SHA protection, and default-off Service Account PAT fallback.
- [Choose PostgreSQL roles and migration execution model](tickets/choose-postgresql-roles-and-migration-execution.md): Separate Migrator/Runtime/Retention roles, advisory-locked Alembic Jobs, transactional DDL, bounded data migrations, roll-forward recovery, and greenfield baseline verification are fixed.
- [Research Codex CLI capabilities for Nexa](tickets/research-codex-cli-capabilities.md): Codex supports structured non-interactive execution but lacks Qoder-style tool allowlists; repository-only reads require a custom permission profile or external sandbox.
- [Research per-user Provider credential encryption](tickets/research-provider-credential-encryption.md): AES-256-GCM envelope encryption with per-credential DEKs, external KEKs, AAD binding, versioned metadata, and separate rotation paths is the recommended baseline.
- [Choose Provider credential lifecycle and isolation](tickets/choose-provider-credential-lifecycle.md): Per-user versioned credentials use local-KEK/AES-GCM envelopes, isolated temporary Provider Homes, atomic activation, explicit rotation/revocation, and exact Review Task snapshots.
- [Choose strong-model synthesis and validation contract](tickets/choose-strong-model-synthesis-contract.md): Versioned input/output JSON contracts, fingerprint-cluster conflict decisions, evidence-backed new findings, deterministic validation, one repair retry, three transient Provider retries, Manual Synthesis fallback, and mandatory human approval are fixed.
- [Prototype Prompt Template and Skill Bundle manifests](tickets/prototype-prompt-and-skill-manifests.md): Canonical JSON v1 manifests, typed variables, read-only tool and Workspace MCP allowlists, closed Provider adaptations, immutable published versions, JCS SHA-256 checksums, structured validation, and Review Task execution snapshots are fixed.

## Not yet specified

No unspecified areas. All 19 child tickets are closed; remaining work is implementation handoff through OpenSpec.

## Out of scope

- Full multi-user login, Membership administration, and role-management UI in the first release.
- Runtime switching between SQLite and PostgreSQL.
- [SQLite data import and cutover](tickets/choose-sqlite-cutover-verification.md): closed as out of scope because PostgreSQL is greenfield and there is no meaningful legacy dataset.
- HPA, Scale to Zero, dynamic replica management, and nested container execution; the first release uses two fixed Reviewer Pods with PostgreSQL Task leases.
- External Secret Manager integration; the first version uses application-level envelope encryption with one deployment master key.
- Per-user physical gh CLI installations, custom download URLs, arbitrary install scripts, and third-party tool marketplaces.
- GitHub organization administration or permissions beyond repository Contents and Pull Requests.
- Public `github.com` App registration and multi-enterprise routing; the first version targets one self-hosted GHES instance.
- PostgreSQL Row-Level Security policies in MVP; Workspace scoping is enforced in the data-access layer and RLS remains a later hardening step.
- General business modules such as Works Bot, Message Platform, and Graphify; only their shared database boundary is considered.
- Works Bot notification delivery and action UI; future notifications may prompt humans but cannot auto-approve, auto-retry, or auto-publish.

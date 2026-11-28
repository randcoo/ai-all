---
title: "Choose PostgreSQL schema and ownership boundaries"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by: []
---

## Question

What exact PostgreSQL schema should Nexa use for Workspaces, Repositories, Review Jobs, Findings, Provider Credentials, Model Profiles, Prompt Templates, Skill Bundles, Workers, Settings, Feature Flags, and Audit Events? Decide column types, keys, constraints, indexes, JSON usage, ownership fields, soft-delete rules, and how legacy SQLite fields map into the new model.

## Resolution

The PostgreSQL target is a new relational model, not a SQLite-compatible lowest-common-denominator schema.

- Use schemas `platform`, `integrations`, `agent_runner`, and temporary `migration_stage`.
- Use UUIDv7 primary keys, native PostgreSQL ENUMs for stable domain states, `timestamptz`, JSONB snapshots, bytea ciphertext, foreign keys, CHECK constraints, partial unique indexes, composite queue indexes, and targeted GIN indexes.
- Keep Users, Workspaces, Memberships, Settings, Feature Flags, and Audit in `platform`.
- Keep Provider catalog/credentials and GitHub App/webhook state in `integrations`.
- Keep Repositories, Review Jobs, Findings, attempts, Prompt/Skill versions, Worker profiles, idempotency, and polling state in `agent_runner`.
- Provider credentials belong to Users; Model Profiles belong to Workspaces; Review Jobs snapshot credential ownership, Provider, Model, Prompt, Skill, and configuration.
- Published Prompt/Skill versions and Review Job snapshots are immutable.
- Worker Profiles are configuration rows; runtime Worker threads are not persisted.
- Add immutable `review_job_attempts` and `finding_publication_attempts` history.
- Normalize polling into repository state, page state, and PR Head state.
- Preserve legacy UUIDs and relationships through a one-time `migration_stage` import; running Jobs become queued and publishing Findings become failed.
- Use Alembic for baseline and migrations; normal application startup does not perform additive DDL.

Full design: [Nexa PostgreSQL Schema Design](../assets/postgresql-schema-design.md).

Architecture decision: [ADR 0001: PostgreSQL is the canonical Nexa server database](../../adr/0001-postgresql-canonical-data-model.md).

# ADR 0001: PostgreSQL is the canonical Nexa server database

Status: Accepted
Date: 2026-11-28

## Context

Nexa began as a single-process SQLite application with an internal queue. The platform is moving toward shared Workspaces, multiple Providers, per-user credentials, GitHub App Webhooks, Prompt/Skill versions, and more Worker capacity. Supporting SQLite and PostgreSQL as equal runtime targets would preserve SQLite-specific queue SQL, rowid ordering, additive migrations, and weak JSON handling in the server model.

The existing SQLite dataset is small, local, and suitable for a one-time import.

## Decision

- PostgreSQL is the canonical database for all server deployments, using the database name `ai_factory`.
- SQLite remains only for zero-config Demo/offline development and tests; there is no runtime database switch.
- The PostgreSQL schema uses native UUID, ENUM, `timestamptz`, JSONB, foreign keys, CHECK constraints, partial indexes, composite indexes, and GIN indexes where justified.
- SQLAlchemy 2 Core with a synchronous Engine and Alembic owns schema creation and migrations.
- Legacy SQLite data is imported once through `migration_stage` tables and transformed into the new relational model.
- Business feature switches live in database Settings; database connection and master-key injection remain deployment configuration.

```mermaid
flowchart LR
    SQLite[Legacy SQLite] --> Stage[migration_stage]
    Stage --> Transform[Validate and transform]
    Transform --> PG[(ai_factory PostgreSQL)]
    PG --> App[Nexa Server]
    SQLite --> Backup[Read-only rollback snapshot]
```

## Consequences

### Positive

- The server model can use PostgreSQL constraints, JSONB, partial indexes, and relational history without compromising for SQLite.
- Queue correctness can use `SELECT ... FOR UPDATE SKIP LOCKED` while the first release remains single Pod.
- Prompt, Skill, Provider, credential, and configuration history can be modeled explicitly.
- Future modules can share `ai_factory` under separate schemas without table-name collisions.
- SQLite Demo behavior remains available without making SQLite a production compatibility target.

### Negative

- Local server development now requires PostgreSQL or a containerized PostgreSQL instance.
- A one-time import and cutover runbook is required.
- SQLAlchemy/Alembic become backend dependencies and migration discipline is mandatory.
- SQLite-specific tests must be separated from PostgreSQL integration tests.

## Migration boundary

The importer preserves existing UUIDs, relationships, timestamps, findings, translations, polling state, and GitHub metadata. Running Jobs become queued and publishing Findings become failed. Legacy automatic-comment fields are preserved only in staging and are not carried into the new domain model.

## References

- [Nexa PostgreSQL Schema Design](../wayfinder/assets/postgresql-schema-design.md)
- [Choose PostgreSQL schema and ownership boundaries](../wayfinder/tickets/choose-postgresql-schema-and-ownership.md)
- [Confirm PostgreSQL, Settings, and Worker direction](../wayfinder/tickets/confirm-postgresql-settings-and-worker-direction.md)

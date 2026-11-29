# ADR 0001: PostgreSQL is the canonical Nexa server database

Status: Accepted
Date: 2026-11-28

## Context

Nexa began as a single-process SQLite application with an internal queue. The platform is moving toward shared Workspaces, multiple Providers, per-user credentials, GitHub App Webhooks, Prompt/Skill versions, and more Worker capacity. Supporting SQLite and PostgreSQL as equal runtime targets would preserve SQLite-specific queue SQL, rowid ordering, additive migrations, and weak JSON handling in the server model.

The existing SQLite data contains only a few test PR reviews. The project is still early development, so the PostgreSQL schema is designed from scratch without importing legacy Jobs or Findings.

## Decision

- PostgreSQL is the canonical database for all server deployments, using the database name `ai_factory`.
- SQLite remains only for zero-config Demo/offline development and tests; there is no runtime database switch.
- The PostgreSQL schema uses native UUID, ENUM, `timestamptz`, JSONB, foreign keys, CHECK constraints, partial indexes, composite indexes, and GIN indexes where justified.
- SQLAlchemy 2 Core with a synchronous Engine and Alembic owns schema creation and migrations.
- PostgreSQL is greenfield. No SQLite Job, Finding, polling, or idempotency data is imported, and no staging schema is created.
- Business feature switches live in database Settings; database connection and master-key injection remain deployment configuration.

```mermaid
flowchart LR
    App[Nexa API / Reviewer Pods] --> PG[(ai_factory PostgreSQL)]
    Demo[SQLite Demo / Offline Tests] --> Memory[Browser or ephemeral store]
    PG --> Alembic[Alembic baseline and migrations]
```

## Consequences

### Positive

- The server model can use PostgreSQL constraints, JSONB, partial indexes, and relational history without compromising for SQLite.
- Queue correctness can use `SELECT ... FOR UPDATE SKIP LOCKED` with Task Leases across two fixed Reviewer Pods.
- Prompt, Skill, Provider, credential, and configuration history can be modeled explicitly.
- Future modules can share `ai_factory` under separate schemas without table-name collisions.
- SQLite Demo behavior remains available without making SQLite a production compatibility target.

### Negative

- Local server development now requires PostgreSQL or a containerized PostgreSQL instance.
- No legacy data import or cutover runbook is required.
- SQLAlchemy/Alembic become backend dependencies and migration discipline is mandatory.
- SQLite-specific tests must be separated from PostgreSQL integration tests.

## Data boundary

SQLite remains a Demo/offline adapter only. PostgreSQL starts with an Alembic baseline and seed data; existing test PRs are reviewed again from scratch. Legacy SQLite automatic-comment fields and historical queue state are not carried into the new domain model.

## References

- [Nexa PostgreSQL Schema Design](../wayfinder/assets/postgresql-schema-design.md)
- [Choose PostgreSQL schema and ownership boundaries](../wayfinder/tickets/choose-postgresql-schema-and-ownership.md)
- [Confirm PostgreSQL, Settings, and Worker direction](../wayfinder/tickets/confirm-postgresql-settings-and-worker-direction.md)

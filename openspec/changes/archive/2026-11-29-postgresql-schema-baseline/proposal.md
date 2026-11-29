# Proposal

## Why

Nexa's next architecture requires a shared PostgreSQL `ai_factory` database for platform configuration and Agent Runner execution. The current SQLite MVP is sufficient for demo/offline development but cannot provide the relational integrity, role separation, immutable snapshots, or multi-Pod coordination required by the closed Wayfinder design.

## What Changes

- Add a greenfield PostgreSQL baseline for the `platform`, `integrations`, and `agent_runner` schemas.
- Add the relational model for Workspaces, Settings, Providers, credentials, GitHub connections, Prompt/Skill versions, Review Jobs/Tasks, Findings, Synthesis, Workers, and Audit Events.
- Add UUID/ENUM/JSONB/timestamptz conventions, foreign keys, CHECK constraints, partial/composite/GIN indexes, and immutable snapshot fields.
- Add separate Migrator, Runtime, and Audit Retention roles with least-privilege grants.
- Add an advisory-locked Alembic baseline with transactional DDL, bounded seed data, and roll-forward recovery.
- Seed Provider codes `qoder` and `codex` plus the initial Issue Catalog.
- Add PostgreSQL-backed migration verification tests and deployment documentation.
- Do not import SQLite data, mutate schema at application startup, or switch the current demo runtime in this change.

## Capabilities

### New Capabilities

- `database/postgresql-persistence`: Canonical relational persistence, constraints, indexes, reference data, and immutable execution snapshots for Nexa platform configuration and Agent Runner.
- `operations/database-migrations`: Versioned, role-separated, advisory-locked schema migration and baseline verification for PostgreSQL.

### Modified Capabilities

None.

## Impact

- Backend SQLAlchemy metadata/models and Alembic configuration.
- PostgreSQL 16 development/test infrastructure and migration tests.
- Deployment configuration and database documentation.
- No frontend behavior, GitHub publication behavior, Provider execution, or SQLite data migration is included.
- Primary references: [PostgreSQL schema design](../../../../docs/wayfinder/assets/postgresql-schema-design.md), [migration design](../../../../docs/wayfinder/assets/postgresql-migration-design.md), and [Manifest contract](../../../../docs/wayfinder/assets/prompt-skill-manifest-design.md).

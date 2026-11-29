# Design

## Context

See [proposal.md](proposal.md) for motivation and [the PostgreSQL schema design](../../../../docs/wayfinder/assets/postgresql-schema-design.md) for the complete relational model. The current application uses SQLite for demo/offline development; this change adds the greenfield PostgreSQL foundation without cutting over runtime behavior.

The implementation must satisfy [PostgreSQL persistence](specs/database/postgresql-persistence/spec.md) and [database migrations](specs/operations/database-migrations/spec.md).

## Goals / Non-Goals

**Goals:**

- Create a reproducible PostgreSQL 16 baseline from an empty `ai_factory` database.
- Represent every table, ENUM, constraint, index, seed, and privilege in the closed Wayfinder design.
- Enforce immutable published versions and execution snapshots at the database seam.
- Provide separate Migrator, Runtime, and Audit Retention privilege boundaries.
- Verify schema, seeds, grants, and immutability with automated tests.

**Non-Goals:**

- Switching the current SQLite demo runtime to PostgreSQL.
- Importing or transforming SQLite data.
- Implementing Settings, GitHub, Provider, Review, or publication APIs.
- Kubernetes deployment, backup automation, RLS, or online schema-change tooling.
- Creating Users, Workspaces, credentials, or Review Jobs as seed data.

## Decisions

### 1. PostgreSQL 16 with three business schemas

Use PostgreSQL 16 and create `platform`, `integrations`, and `agent_runner` in `ai_factory`. Keep `public.alembic_version` as the sole operational metadata table outside the three business schemas.

Alternative considered: placing Alembic metadata in `platform`. It adds bootstrap ordering complexity because the version table is inspected before the first revision creates its schema.

### 2. SQLAlchemy metadata and Alembic baseline

Use SQLAlchemy 2 metadata as the canonical model and Alembic autogenerate only as a comparison aid. The initial revision is hand-reviewed and creates objects in dependency order:

1. Schemas and ENUM types.
2. Tables and foreign keys.
3. CHECK constraints and immutable-column triggers.
4. Indexes and partial unique indexes.
5. Reference seeds.
6. Runtime and Retention grants.

Alternative considered: runtime `metadata.create_all()`. It cannot express reviewed migration history, role grants, seeds, or deployment ordering safely.

### 3. Explicit role bootstrap outside the baseline transaction

Provision `nexa_migrator`, `nexa_runtime`, and `nexa_audit_retention` through an operator bootstrap script or platform process. Alembic verifies role presence, grants schema/table privileges, and fails clearly when a role is missing.

Alternative considered: creating roles inside Alembic. PostgreSQL roles are cluster-level and require privileges that the Migrator should not retain.

### 4. Transactional, advisory-locked migrations

Acquire a stable PostgreSQL transaction-level advisory lock before reading the Alembic version. Run the baseline and each compatible revision in one transaction. Competing migration jobs wait, then re-read the current version.

Alternative considered: application-level locks or Kubernetes replicas. They do not serialize different deployment tools against the same database.

### 5. Database-enforced immutability

Use partial unique indexes for one published Prompt/Skill version and one running Synthesis per Job. Use triggers to reject changes to protected columns on published/archived versions and on Task/Synthesis snapshot columns after creation. Lifecycle status transitions remain allowed.

Alternative considered: application-only checks. Multiple API/Worker processes and direct SQL would weaken the invariant.

### 6. Append-only Audit Events with bounded retention

Deny Audit Event updates. Permit deletion only to `nexa_audit_retention`; business roles receive insert/select privileges only. This preserves append-only behavior while allowing the dedicated retention job to delete expired rows.

Alternative considered: no database enforcement. It would allow accidental mutation through ordinary runtime SQL.

### 7. Canonical manifest checks remain application-validated

PostgreSQL CHECK constraints enforce manifest kind, schema version, row version/status alignment, and checksum shape. Full JSON Schema, placeholder, compatibility, and JCS hash validation remain in the Manifest module before persistence.

Alternative considered: database JSON Schema extensions. They add deployment complexity and duplicate the canonical validation module.

### 8. No destructive baseline downgrade

The baseline has no destructive downgrade. Recovery fixes the environment or migration and rolls forward. Future destructive changes use expand → migrate → contract.

Alternative considered: automatic `alembic downgrade base`. It is unsafe for a production baseline and unnecessary for greenfield recovery.

## Risks / Trade-offs

- **Large transactional baseline** → Keep the initial revision bounded, measure execution on PostgreSQL 16, and split only independently deployable future changes.
- **Native ENUM evolution** → Use ENUMs only for closed states; add values through explicit reviewed migrations and avoid frequent renames/removals.
- **JSONB schema drift** → Keep canonical validation in versioned code and compare representative snapshots in tests.
- **Role bootstrap differs by environment** → Provide idempotent bootstrap SQL, fail fast on missing roles, and test grants with non-superuser connections.
- **Trigger complexity** → Name triggers deterministically, test allowed lifecycle transitions and denied protected-column updates, and document trigger behavior.
- **Generated migrations miss database objects** → Review the baseline manually and run schema-drift comparisons in CI.

## Migration Plan

1. Add PostgreSQL 16 test infrastructure, SQLAlchemy models, Alembic configuration, and role bootstrap SQL.
2. Implement the three schemas, ENUMs, tables, keys, checks, triggers, and indexes.
3. Add deterministic Provider and Issue Catalog seeds plus least-privilege grants.
4. Add tests for empty-database upgrade, constraints, immutability, seeds, grants, lock serialization, and failure rollback.
5. Document local and deployment migration commands and verify `alembic current` matches head.
6. Deploy the Migration Job before any future PostgreSQL-backed API/Reviewer rollout.

Rollback strategy: stop rollout and repair forward. Use a tested downgrade only for a future revision that explicitly supports one.

## Open Questions

None for this change.

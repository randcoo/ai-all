---
title: "Choose PostgreSQL roles and migration execution model"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

How should Nexa separate PostgreSQL migration ownership from the runtime application role, grant schema/table privileges, execute Alembic in local and Kubernetes environments, handle transactional DDL and failed migrations, and verify a greenfield baseline? Decide the minimum role model and operational safeguards without adding unnecessary database complexity.

## Resolution

The PostgreSQL role and migration model is resolved as follows:

- Three required roles: `nexa_migrator`, `nexa_runtime`, and `nexa_audit_retention`.
- Migrator owns schemas and DDL; Runtime has business DML/sequence privileges only; Retention can delete only expired Audit Events.
- Local migrations run through Alembic CLI; Kubernetes runs a dedicated Migration Job before application rollout.
- Application startup verifies revision but never performs DDL.
- A PostgreSQL Advisory Lock serializes migrations per database.
- Transactional DDL is the default; large data migrations use explicit, idempotent, bounded batches.
- Failed migrations stop deployment; roll-forward is preferred and downgrade requires explicit tested support.
- No SQLite import exists. Future data migrations are versioned Alembic revisions with recovery documentation.
- Greenfield baseline verification covers schema, constraints, indexes, seeds, privileges, Audit, and application smoke tests.
- Migration audit records revision, direction, duration, actor, environment, result, and sanitized errors.
- Every environment uses independent databases and role credentials.

Full design: [PostgreSQL Roles and Migration Execution Design](../assets/postgresql-migration-design.md).

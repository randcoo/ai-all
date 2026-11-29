# PostgreSQL Roles and Migration Execution Design

Status: proposed Wayfinder resolution asset
Scope: greenfield `ai_factory` schema ownership, database roles, Alembic execution, concurrency, transactions, failure recovery, data migrations, baseline verification, and environment isolation

## 1. Role model

| Role | Owner | Purpose | DDL | DML | Delete |
| --- | --- | --- | --- | --- | --- |
| `nexa_migrator` | Platform/DB operator | Schema creation, Alembic migrations, seed data | Yes | Yes | Yes |
| `nexa_runtime` | Application team | API and Reviewer Pods | No | Business tables only | Business tables only |
| `nexa_audit_retention` | Platform scheduler | Expired Audit Event cleanup | No | No | `platform.audit_events` only |

Optional `nexa_readonly` is deferred until reporting requirements exist.

No role uses Superuser, `CREATEDB`, `CREATEROLE`, or cross-environment credentials.

## 2. Privilege boundary

```mermaid
flowchart LR
    Migrator[nexa_migrator] -->|owns / alters| Schema[(platform / integrations / agent_runner)]
    Runtime[nexa_runtime] -->|DML only| Schema
    Retention[nexa_audit_retention] -->|bounded delete| Audit[(audit_events)]
    Alembic[Alembic CLI] --> Migrator
    API[API / Reviewer Pods] --> Runtime
    Cleanup[Retention Job] --> Retention
```

- Migrator owns schemas, tables, indexes, constraints, ENUM types, and seed objects.
- Runtime receives `USAGE` on schemas/sequences and `SELECT/INSERT/UPDATE/DELETE` on required tables.
- Runtime cannot create/alter/drop objects, become Owner, or bypass constraints.
- Retention receives only `DELETE` on `platform.audit_events` and the minimum schema usage required.
- Privilege changes are versioned through Alembic where practical and documented in runbooks.

## 3. Execution model

### Local development

```bash
alembic upgrade head
alembic current
```

Developers use a local Migrator DSN. The application runtime DSN is separate.

### Kubernetes

- A dedicated Migration Job runs the same image with `command: alembic upgrade head`.
- Helm/pre-deploy hook ordering ensures migration success before API/Reviewer rollout.
- The Job has a bounded timeout, retry policy, and non-root security context.
- Migration DSN is injected from a Kubernetes Secret.
- Application startup verifies the expected Alembic revision but never performs DDL.

## 4. Concurrency control

- Acquire a PostgreSQL transaction-level Advisory Lock before reading/applying migrations.
- Only one migration process may run per database.
- A competing process waits for the lock or fails clearly; it never silently skips.
- The lock is released automatically on transaction completion or connection loss.

## 5. Transaction strategy

### Schema migrations

- PostgreSQL supports transactional DDL.
- Each revision uses one transaction where the operations are compatible.
- Constraint creation that requires a table scan may be split into a separately documented revision.

### Data migrations

- Large data conversions are separate revisions.
- Use bounded batches, idempotent predicates, progress logging, and explicit commit points.
- Avoid long-running transactions that hold locks or bloat WAL.
- Destructive changes follow expand → migrate → contract, never a single irreversible step.

## 6. Failure and rollback

| Failure | Required behavior |
| --- | --- |
| DDL failure | Transaction rolls back; deployment stops |
| Seed failure | Revision rolls back; no partial seed remains |
| Data migration interruption | Resume from documented checkpoint; no duplicate effects |
| Application incompatibility | Stop rollout; repair forward or execute a tested downgrade |
| Production data risk | Take a verified backup before migration |

Roll-forward is the default recovery path. Downgrade is allowed only when the revision explicitly implements and tests it.

## 7. Data migration policy

- No SQLite import is designed.
- Future data migrations must be explicit Alembic revisions.
- Each data revision documents preconditions, batch size, idempotency, expected duration, locking impact, and recovery steps.
- Application startup never performs implicit data conversion.
- Migration code is reviewed like production code and covered by tests.

## 8. Greenfield baseline verification

A release candidate must pass the following on an empty PostgreSQL database:

1. `alembic upgrade head` completes from zero.
2. `alembic current` matches the expected head.
3. All schemas, ENUMs, tables, constraints, and indexes exist.
4. Provider Catalog and Issue Catalog seed counts match expectations.
5. Runtime role can perform required DML but cannot execute DDL.
6. Audit Event insert works and retention role cannot modify business tables.
7. API health, Swagger, and smoke tests pass using the runtime DSN.
8. Migration Job succeeds in a clean Kubernetes namespace.

Schema drift checks compare the migrated database with the expected model before release.

## 9. Audit and observability

Each migration emits an Audit Event or structured migration record containing:

- environment;
- revision and direction;
- start/end timestamps and duration;
- actor or CI identity;
- result;
- sanitized error code/message.

Never log DSNs, passwords, tokens, or private keys. Kubernetes Job logs and Audit Events provide complementary retention.

## 10. Environment isolation

- Development, staging, and production use separate databases.
- Each environment has separate Migrator, Runtime, and Retention credentials.
- No Superuser or shared Migrator password is used by application workloads.
- Secret rotation is documented and tested.
- Production migrations require an operator or controlled CI identity.

## 11. Deep Database Migration interface

| Operation | Responsibility |
| --- | --- |
| `acquire_lock()` | Serialize migrations for one database |
| `upgrade(target)` | Validate current revision and apply forward migrations |
| `downgrade(target)` | Execute only explicitly supported rollback |
| `verify_baseline()` | Check schema, seeds, privileges, and smoke gates |
| `record_result()` | Persist sanitized migration audit metadata |

Callers do not implement lock handling, transaction boundaries, backup checks, or schema drift validation.

## 12. Deliberate deferrals

- Online schema-change tooling for very large tables.
- Automatic backup orchestration inside Nexa.
- Multi-region database migration.
- Read-only reporting role.
- Row-Level Security policies.

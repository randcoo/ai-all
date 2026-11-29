# Tasks

## 1. PostgreSQL development and migration setup

- [ ] 1.1 Add PostgreSQL 16 development/test configuration and required Python dependencies; verify a clean test database accepts connections from the test runner.
- [ ] 1.2 Configure Alembic with separate Migrator and Runtime DSNs, `public.alembic_version`, and no startup DDL; verify `alembic current` reports the expected revision after upgrade and startup performs no schema writes.
- [ ] 1.3 Add idempotent bootstrap SQL for `nexa_migrator`, `nexa_runtime`, and `nexa_audit_retention`; verify non-superuser role tests show Runtime cannot execute DDL and Retention cannot modify business tables.

## 2. Relational schema baseline

- [ ] 2.1 Implement SQLAlchemy models and baseline DDL for `platform`; verify Users, Workspaces, Memberships, Settings, Feature Flags, and Audit Events satisfy the designed keys, checks, and indexes.
- [ ] 2.2 Implement SQLAlchemy models and baseline DDL for `integrations`; verify Provider, credential, GitHub, and managed-tool relationships reject invalid foreign keys and preserve write-only credential references.
- [ ] 2.3 Implement SQLAlchemy models and baseline DDL for `agent_runner`; verify Review Plans/Tasks, raw and Final Findings, Synthesis, lineage, manifests, snapshots, and publication tables match the closed schema design.
- [ ] 2.4 Add native ENUMs, deterministic constraint/index names, partial unique indexes, and the initial revision in dependency order; verify `alembic upgrade head` and `alembic downgrade base` behavior are explicitly tested, with no destructive baseline downgrade provided.
- [ ] 2.5 Add immutable-version, immutable-snapshot, and append-only Audit Event triggers; verify published content and Task snapshot columns reject updates while allowed lifecycle transitions still succeed.
- [ ] 2.6 Add Provider and Issue Catalog seeds plus Runtime/Retention grants; verify seed counts are exact, reruns are idempotent, Runtime can perform required DML, and Retention can delete only expired Audit Events.

## 3. Migration operations and verification

- [ ] 3.1 Add transaction-level advisory locking around Alembic version reads and upgrades; verify two concurrent migration processes serialize and the second re-reads the current revision.
- [ ] 3.2 Keep baseline DDL and seeds transactional; verify an intentionally failed baseline leaves no partial schemas, tables, seeds, or applied revision.
- [ ] 3.3 Add a baseline verification command for schemas, ENUMs, tables, constraints, indexes, seeds, and grants; verify it passes on a fresh migrated database and fails when an expected object is removed.
- [ ] 3.4 Add sanitized migration result records and documentation; verify logs contain revision, direction, duration, actor, and result but no DSN, password, token, or private key.

## 4. Documentation and integration gates

- [ ] 4.1 Update backend configuration, data-model, security, and testing documentation with PostgreSQL 16, role bootstrap, migration commands, and roll-forward recovery; verify every documented command against a clean database.
- [ ] 4.2 Add a CI migration job that starts from an empty PostgreSQL 16 database; verify upgrade, baseline verification, constraint tests, immutability tests, and privilege tests pass in one run.
- [ ] 4.3 Run the final integration gate with the Runtime DSN; verify business DML succeeds, DDL fails, Audit retention boundaries hold, and application startup never mutates schema.

## Workflow follow-up

- Review and approve the proposal, specs, design, and task breakdown before implementation.
- Implement tasks in dependency order and keep the change unarchived until all verification gates pass.
- Archive the change after review so the two new capabilities become canonical OpenSpec specs.

# operations/database-migrations Specification

## Purpose

Defines how Nexa applies and verifies PostgreSQL schema changes in deployment and development environments. It separates migration authority from runtime access and makes baseline execution atomic, serialized, and recoverable.

## Requirements

### Requirement: Database role separation

The system SHALL provide distinct Migrator, Runtime, and Audit Retention roles. Only the Migrator role SHALL own schemas and execute DDL; the Runtime role SHALL have business-data privileges without DDL; the Retention role SHALL delete expired Audit Events only.

#### Scenario: Runtime attempts schema change

- **WHEN** the Runtime role attempts `CREATE TABLE`
- **THEN** PostgreSQL denies the operation

#### Scenario: Retention attempts business-data change

- **WHEN** the Audit Retention role attempts to update a Review Job
- **THEN** PostgreSQL denies the operation

### Requirement: Serialized migration execution

The system SHALL acquire a PostgreSQL advisory lock before reading or changing the Alembic version and SHALL hold it for the full migration run.

#### Scenario: Two migration jobs start concurrently

- **WHEN** two Alembic jobs target the same database at the same time
- **THEN** only one proceeds while the other waits for the advisory lock
- **AND** the second job re-reads the current version after acquiring the lock

### Requirement: Atomic baseline migration

The system SHALL execute baseline schemas, ENUMs, tables, constraints, indexes, seed data, and grants in one transaction where PostgreSQL supports the operations.

#### Scenario: Baseline fails before completion

- **WHEN** any baseline DDL or seed operation fails
- **THEN** the transaction rolls back all baseline objects and seed rows
- **AND** Alembic does not record the baseline revision as applied

### Requirement: Roll-forward recovery

The system SHALL recover from failed migrations by fixing the migration or environment and rerunning forward, rather than relying on destructive down migrations for baseline recovery.

#### Scenario: Transient baseline failure is repaired

- **WHEN** a failed baseline is rerun after the underlying issue is fixed
- **THEN** the complete baseline is applied exactly once
- **AND** the recorded Alembic revision matches the database objects

### Requirement: Bounded seed and data migrations

The system SHALL keep seed operations bounded and SHALL batch any future data migration with explicit progress and restart safety.

#### Scenario: Baseline seed rerun

- **WHEN** baseline reference seeds are applied
- **THEN** Provider and Issue Catalog rows are inserted deterministically without duplicates

### Requirement: Explicit migration execution

The system SHALL run migrations only through an explicit deployment job or operator command and SHALL NOT mutate schema during normal application startup.

#### Scenario: Application startup

- **WHEN** the API or Reviewer process starts
- **THEN** it verifies connectivity but does not create or alter tables
- **AND** a missing or stale schema produces a clear startup error

### Requirement: Greenfield baseline verification

The system SHALL verify a baseline created from an empty database for expected schemas, ENUMs, tables, constraints, indexes, seed rows, and role grants.

#### Scenario: Empty database verification

- **WHEN** the baseline verification command runs after migration
- **THEN** it reports every expected object and grant as present
- **AND** it fails when any expected object or grant is missing

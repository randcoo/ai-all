# database/postgresql-persistence Specification

## Purpose

Defines the canonical PostgreSQL persistence contract for Nexa platform configuration and Agent Runner domain records. It ensures a fresh database has the relational structure, integrity rules, reference data, and immutable snapshots required by downstream modules.

## Requirements

### Requirement: Canonical PostgreSQL schemas

The system SHALL create the `platform`, `integrations`, and `agent_runner` schemas in the `ai_factory` database and SHALL NOT create a legacy migration or SQLite staging schema.

#### Scenario: Fresh database baseline

- **WHEN** the baseline migration runs against an empty `ai_factory` database
- **THEN** exactly the three canonical schemas and their designed objects exist
- **AND** no SQLite import or legacy staging objects are created

### Requirement: Relational integrity conventions

The system SHALL use application-generated UUID primary keys, native ENUM types for closed state sets, JSONB for immutable snapshots and extensible manifests, `timestamptz` for timestamps, foreign keys, and CHECK constraints defined by the schema design.

#### Scenario: Invalid relationship is rejected

- **WHEN** a Review Task references a Review Job that does not exist
- **THEN** PostgreSQL rejects the insert
- **AND** no partial Task row is persisted

#### Scenario: Invalid closed state is rejected

- **WHEN** a Finding severity is outside the designed ENUM
- **THEN** PostgreSQL rejects the write

### Requirement: Published versions are immutable

The system SHALL enforce one published version per Prompt Template or Skill Bundle and SHALL reject content changes to published or archived versions.

#### Scenario: Duplicate published Prompt version

- **WHEN** a second published version is inserted for the same Prompt Template
- **THEN** the partial unique constraint rejects the insert

#### Scenario: Published manifest content changes

- **WHEN** an update attempts to change a published Prompt or Skill manifest
- **THEN** the database or persistence module rejects the update
- **AND** the published checksum remains unchanged

### Requirement: Review execution snapshots are immutable

The system SHALL persist Prompt, Skill, Provider, credential, and Synthesis snapshots required to reproduce a Review Task or Synthesis Run without depending on later configuration edits.

#### Scenario: Source version changes after Task creation

- **WHEN** a new Prompt or Skill version is published after a Review Task is created
- **THEN** the existing Task snapshot and checksums remain unchanged
- **AND** Task retries reuse the original snapshot

### Requirement: Manifest storage is internally consistent

The system SHALL store canonical Prompt and Skill manifests with matching kind, schema version, version, status, and `sha256:` checksum fields.

#### Scenario: Manifest metadata mismatches row metadata

- **WHEN** a Prompt version row has version `3` but its manifest declares version `4`
- **THEN** PostgreSQL rejects the row

#### Scenario: Malformed checksum

- **WHEN** a manifest checksum does not match `sha256:` followed by 64 lowercase hexadecimal characters
- **THEN** PostgreSQL rejects the row

### Requirement: Baseline reference data

The system SHALL seed Provider codes `qoder` and `codex` and the initial Issue Catalog defined by the schema design.

#### Scenario: Reference lookup after baseline

- **WHEN** the baseline completes on a fresh database
- **THEN** both Provider codes and all initial Issue Catalog rows are queryable
- **AND** no User, Workspace, Review Job, or credential Secret is seeded

### Requirement: Concurrency and query constraints

The system SHALL include the designed queue, lease, lineage, publication, and partial uniqueness indexes, including one running Synthesis per Review Job.

#### Scenario: Concurrent Synthesis for one Job

- **WHEN** a second running Synthesis Run is inserted for a Review Job that already has one
- **THEN** the partial unique index rejects the second row

### Requirement: No SQLite import or startup schema mutation

The system SHALL ignore existing SQLite demo data and SHALL NOT perform additive schema changes during normal application startup.

#### Scenario: Startup with an existing SQLite demo file

- **WHEN** the PostgreSQL-backed application starts while a SQLite demo file exists
- **THEN** no SQLite rows are imported
- **AND** PostgreSQL schema version changes only through an explicit migration run

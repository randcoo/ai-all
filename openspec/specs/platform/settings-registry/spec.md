# platform/settings-registry Specification

## Purpose

Defines the canonical behavior for Nexa Settings and Feature Flags across API, Worker, and future module callers. It ensures configuration is typed, scoped, auditable, safely concurrent, and reproducible in Review Job snapshots.

## Requirements

### Requirement: Code-defined Registry

The system SHALL expose only Setting and Feature Flag definitions registered in code and SHALL reject unknown keys or flag codes.

#### Scenario: Unknown Setting key

- **WHEN** a caller reads or mutates an unregistered Setting key
- **THEN** the system returns a typed not-found or schema error
- **AND** no arbitrary Setting row is created

#### Scenario: Initial catalog is available

- **WHEN** a caller lists definitions
- **THEN** the response includes the initial Global and Workspace keys and Feature Flag defaults from the Settings design

### Requirement: Typed value validation

The system SHALL validate Setting values against the Registry type and schema before persistence and SHALL reject Secret plaintext or ciphertext in generic Settings.

#### Scenario: Invalid enum value

- **WHEN** `agent_runner.review.default_language` is set to an unsupported language
- **THEN** the system returns `setting.schema_violation`
- **AND** the previous value remains unchanged

#### Scenario: Secret material submitted

- **WHEN** a generic Setting contains a token, password, ciphertext, or private-key field
- **THEN** validation rejects the value
- **AND** no Secret value is written or audited

### Requirement: Scope precedence

The system SHALL resolve effective values in this order: Workspace override, Global override, Registry default.

#### Scenario: Workspace overrides Global

- **WHEN** both Global and Workspace define a value for the same key
- **THEN** the effective response uses the Workspace value and source `workspace`

#### Scenario: Delete Workspace override

- **WHEN** a Workspace override is deleted
- **THEN** the effective value falls back to the Global override or Registry default
- **AND** deletion does not create a null override

### Requirement: Incompatible stored values fail closed

The system SHALL block resolution with a typed configuration error when a stored value is incompatible with the active Registry schema.

#### Scenario: Stored schema version is incompatible

- **WHEN** a stored Setting cannot validate against the active definition
- **THEN** resolution returns `setting.schema_incompatible`
- **AND** the system does not silently use a lower-precedence value

### Requirement: Independent Feature Flag resolution

The system SHALL resolve Feature Flags independently from Settings using Workspace override, Global override, then Registry default.

#### Scenario: Flag defaults false

- **WHEN** no Global or Workspace flag row exists
- **THEN** the effective flag uses the Registry default
- **AND** core Review remains disabled until setup is complete

#### Scenario: Flag update requires reason

- **WHEN** a caller mutates a Feature Flag without a non-empty reason
- **THEN** the system returns `feature_flag.reason_required`
- **AND** the flag remains unchanged

### Requirement: Optimistic concurrency

The system SHALL return an ETag for mutable Setting and Feature Flag state and SHALL require a matching `If-Match` value for mutation.

#### Scenario: Missing precondition

- **WHEN** a mutation request omits `If-Match`
- **THEN** the system returns 428 with code `settings.precondition_required`
- **AND** no mutation occurs

#### Scenario: Stale precondition

- **WHEN** `If-Match` does not match current state
- **THEN** the system returns 409 with code `settings.version_conflict`
- **AND** no mutation or Audit Event occurs

### Requirement: Atomic audited mutation

The system SHALL persist each successful Setting or Feature Flag mutation and its redacted Audit Event in the same transaction.

#### Scenario: Audit insert fails

- **WHEN** the Audit Event cannot be written during a Setting update
- **THEN** the Setting update rolls back
- **AND** the response reports storage failure

### Requirement: Immutable configuration snapshots

The system SHALL produce a validated snapshot containing effective values, sources, schema versions, resource references, and relevant Feature Flag values for a Review Job.

#### Scenario: Settings change after snapshot

- **WHEN** a Setting or Feature Flag changes after a Review Job snapshot is created
- **THEN** the existing snapshot remains unchanged
- **AND** a new snapshot is required to observe the change

### Requirement: Stable HTTP error contract

The system SHALL return Settings errors as RFC 9457 `application/problem+json` with stable status and code fields.

#### Scenario: Schema violation response

- **WHEN** a Setting value fails validation
- **THEN** the response status is 400
- **AND** the body contains `type`, `title`, `status`, `code`, `detail`, and field errors

### Requirement: Authorization and availability boundary

The system SHALL enforce the future role boundary and SHALL return 503 when PostgreSQL Runtime storage is unavailable.

#### Scenario: Member attempts global mutation

- **WHEN** a Member attempts to mutate a Global Setting or Feature Flag
- **THEN** the system returns 403 `settings.forbidden`
- **AND** no mutation occurs

#### Scenario: PostgreSQL Runtime is unavailable

- **WHEN** a Settings route is called without usable Runtime storage
- **THEN** the system returns 503 `settings.unavailable`
- **AND** it does not fall back to SQLite or environment variables

### Requirement: Authoritative execution enforcement

The system SHALL treat resolved Feature Flags as authoritative for PostgreSQL API and Worker execution, not only Console presentation. Disabled execution SHALL return stable typed errors, Settings storage/validation failure SHALL fail closed, and read/status access SHALL remain available for existing data.

#### Scenario: Console and Worker disagree

- **WHEN** a Feature Flag is disabled in PostgreSQL
- **THEN** direct API/Worker execution is denied even if a client bypasses the Console

#### Scenario: Flag storage unavailable

- **WHEN** an execution path cannot resolve its required flags
- **THEN** it returns 503 `feature_gates.unavailable`
- **AND** it does not use Registry defaults as an availability fallback

# agent-runner/prompt-templates Specification

## Purpose

Defines how Nexa stores, publishes, and snapshots versioned Prompt Template manifests. It ensures review instructions are validated, immutable after publication, checksum-bound, and rendered deterministically for Review Tasks.

## Requirements

### Requirement: Versioned JSON manifests

The system SHALL store Prompt Templates as Workspace-scoped versioned JSON manifests with `kind`, `schema_version`, `key`, `version`, `status`, `variables`, and `content`.

#### Scenario: Invalid manifest shape

- **WHEN** a manifest has unknown fields, wrong kind/schema version, or mismatched row version/status
- **THEN** validation rejects it before persistence

### Requirement: Typed variable declarations

The system SHALL support string, integer, number, and boolean variables with required flags and reject undeclared placeholders.

#### Scenario: Undeclared placeholder

- **WHEN** content references `{{missing}}` without a declaration
- **THEN** the system returns `prompt_template.undeclared_variable`
- **AND** the draft is not saved or published

### Requirement: Immutable publication lifecycle

The system SHALL allow draft edits but reject content changes to published or archived versions and SHALL keep one published version per Template.

#### Scenario: Publish a newer version

- **WHEN** a new draft is published
- **THEN** the previous published version becomes archived
- **AND** the new version becomes published in one transaction

#### Scenario: Edit published content

- **WHEN** an update changes a published or archived manifest, version, or checksum
- **THEN** the database rejects the update

### Requirement: Canonical checksums

The system SHALL compute a `sha256:` checksum over canonical manifest content excluding lifecycle status.

#### Scenario: Same content different key order

- **WHEN** equivalent manifest objects use different JSON key order
- **THEN** they produce the same checksum

#### Scenario: Content changes

- **WHEN** manifest content or version changes
- **THEN** the checksum changes

### Requirement: Optimistic concurrency

The system SHALL return strong ETags and require matching `If-Match` for draft update, publish, archive, and delete.

#### Scenario: Stale publish request

- **WHEN** `If-Match` is stale
- **THEN** the system returns 409
- **AND** no version state or Audit Event changes

### Requirement: Deterministic variable rendering

The system SHALL render placeholders once using typed runtime values and SHALL fail on missing required values, type mismatches, or unresolved placeholders.

#### Scenario: Required value missing

- **WHEN** a required variable has no runtime value
- **THEN** snapshot creation returns `prompt_template.missing_value`
- **AND** no Task snapshot is produced

#### Scenario: Literal placeholder value

- **WHEN** a variable value itself contains `{{other}}`
- **THEN** it remains literal and is not rendered again

### Requirement: Immutable Task snapshots

The system SHALL snapshot only published versions and include manifest, checksum, resolved variables, and rendered-content hash.

#### Scenario: Later draft changes

- **WHEN** a new draft is edited after a Task snapshot is created
- **THEN** the existing snapshot remains unchanged

### Requirement: Workspace scope and audit

The system SHALL scope all operations to the Workspace and SHALL record redacted create/update/publish/archive/delete Audit Events.

#### Scenario: Cross-Workspace access

- **WHEN** a caller uses another Workspace ID
- **THEN** the system returns 404 and does not expose the Template

#### Scenario: Publish audit

- **WHEN** a version is published
- **THEN** Audit contains Template/version IDs and checksum only, without rendered runtime values

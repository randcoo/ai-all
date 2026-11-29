# agent-runner/model-profiles Specification

## Purpose

Defines how Nexa stores and manages Workspace-scoped Provider/model profiles used by Review Plans and Tasks. It ensures model configuration is validated, credential-free, optimistic, auditable, and stable when snapshotted.

## Requirements

### Requirement: Workspace-scoped Model Profiles

The system SHALL create Model Profiles only for existing Workspaces and SHALL scope every read and mutation to that Workspace.

#### Scenario: Unknown Workspace

- **WHEN** a caller creates or reads a Model Profile for a missing Workspace
- **THEN** the system returns 404
- **AND** no Profile is created

#### Scenario: Cross-Workspace access

- **WHEN** a caller requests a Profile through a different Workspace
- **THEN** the system returns 404 rather than exposing the Profile

### Requirement: Enabled Provider validation

The system SHALL accept only Provider codes that exist and are enabled in the Provider Catalog.

#### Scenario: Disabled Provider

- **WHEN** a Profile selects a disabled or unknown Provider
- **THEN** the system returns 404 `model_profile.provider_not_found`
- **AND** no Profile is persisted

### Requirement: Closed model parameters

The system SHALL accept only documented non-secret model parameters with validated types and ranges.

#### Scenario: Invalid temperature

- **WHEN** temperature is outside 0–2 or is not numeric
- **THEN** the system returns 400 `model_profile.parameter_invalid`
- **AND** the previous Profile remains unchanged

#### Scenario: Secret or command parameter

- **WHEN** parameters include token, password, command, URL, hook, or arbitrary tool configuration
- **THEN** validation rejects the request
- **AND** no Secret or executable value is stored

### Requirement: One default per Workspace and Provider

The system SHALL allow at most one non-deleted default Model Profile per Workspace and Provider and SHALL switch defaults atomically.

#### Scenario: Select a new default

- **WHEN** a Workspace selects a new default for a Provider
- **THEN** the previous default is cleared
- **AND** the new default is set in one transaction

#### Scenario: Concurrent default selection

- **WHEN** two Profiles attempt to become default for the same Workspace and Provider
- **THEN** the partial unique constraint prevents two defaults

### Requirement: Optimistic concurrency

The system SHALL return strong ETags and require matching `If-Match` for update, delete, and default changes.

#### Scenario: Missing If-Match

- **WHEN** a mutation omits `If-Match`
- **THEN** the system returns 428
- **AND** no mutation occurs

#### Scenario: Stale If-Match

- **WHEN** the supplied ETag is stale
- **THEN** the system returns 409
- **AND** no mutation or Audit Event occurs

### Requirement: Soft delete and historical snapshots

The system SHALL soft-delete Profiles and SHALL preserve immutable references used by existing Review Tasks.

#### Scenario: Delete a referenced Profile

- **WHEN** a Model Profile referenced by a Review Task is deleted
- **THEN** the Profile is marked deleted but the historical Task reference remains valid

### Requirement: Metadata-only API and audit

The system SHALL return only non-secret Profile metadata and SHALL record redacted create/update/delete/default Audit Events.

#### Scenario: Read Profile

- **WHEN** a caller reads a Profile
- **THEN** the response contains Provider, model ID, validated parameters, default status, ETag, and timestamps only

#### Scenario: Profile mutation

- **WHEN** a Profile mutation succeeds
- **THEN** its Audit Event contains IDs and non-secret changed fields only

### Requirement: Credential-free snapshot reference

The system SHALL snapshot Model Profile ID, Workspace, Provider, model ID, and validated parameters without embedding Provider Credentials.

#### Scenario: Review Task snapshot

- **WHEN** a future Review Task snapshots a Model Profile
- **THEN** the snapshot contains no credential ID, Secret, ciphertext, or token

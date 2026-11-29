# integrations/github-app-routing Specification

## Purpose

Defines how Nexa configures one GitHub Enterprise Server Internal App and routes signed webhook deliveries and repository access through explicit Workspace bindings. It ensures Secret references remain write-only, duplicate or stale events are ignored safely, and PAT fallback is explicit and default-off.

## Requirements

### Requirement: One configured GHES instance

The system SHALL support one configurable GitHub Enterprise Server host and SHALL reject public `github.com` as an Enterprise target.

#### Scenario: Public GitHub host

- **WHEN** a caller configures `github.com` as the Enterprise host
- **THEN** the system returns 400 `github_app.public_host_forbidden`

### Requirement: Secret-reference App configuration

The system SHALL store only client ID and Secret references for App private key and webhook signing Secret.

#### Scenario: Raw private key submitted

- **WHEN** a request includes private-key or webhook-secret material instead of a reference
- **THEN** validation rejects it and no raw Secret is stored

### Requirement: Installation token adapter

The system SHALL obtain Installation tokens through an injected GitHub client and SHALL NOT persist raw tokens in domain rows or API responses.

#### Scenario: Client unavailable

- **WHEN** token issuance is requested without a configured GitHub client
- **THEN** the system returns 503 `github_app.client_unavailable`

### Requirement: Signed webhook verification

The system SHALL verify `X-Hub-Signature-256` against the raw request body using HMAC-SHA256 and constant-time comparison before parsing or routing.

#### Scenario: Invalid signature

- **WHEN** the signature is missing or invalid
- **THEN** the system returns 401
- **AND** no Webhook Delivery row is created

### Requirement: Delivery deduplication

The system SHALL persist each accepted GitHub delivery ID once and SHALL return the prior result for duplicates.

#### Scenario: Duplicate delivery

- **WHEN** the same delivery ID is received again
- **THEN** the system does not create a second row or repeat routing side effects

### Requirement: Workspace routing

The system SHALL route an Installation event only through an active Workspace binding and SHALL ignore unbound deliveries without creating Review Jobs.

#### Scenario: Unbound Installation

- **WHEN** a valid delivery belongs to an Installation with no active Workspace binding
- **THEN** the delivery is stored as ignored
- **AND** no Workspace mutation occurs

### Requirement: Primary binding uniqueness

The system SHALL allow at most one primary Installation binding per Workspace and SHALL switch primary status atomically.

#### Scenario: New primary binding

- **WHEN** another Installation becomes primary for a Workspace
- **THEN** the previous primary is cleared in the same transaction

### Requirement: Repository access modes

The system SHALL register repositories with exactly one valid access mode: GitHub App Installation, Service Account PAT, or read-only.

#### Scenario: Invalid App repository access

- **WHEN** App mode lacks an Installation or also includes a Service Account connection
- **THEN** the database or service rejects the registration

### Requirement: Stale-SHA protection

The system SHALL ignore PR events whose `updated_at` is not newer than the stored PR state.

#### Scenario: Older synchronize event

- **WHEN** an older PR event arrives after a newer Head SHA was stored
- **THEN** the delivery is marked ignored and stored Head SHA remains unchanged

### Requirement: Default-off PAT fallback

The system SHALL use Service Account PAT fallback only when an explicit active Workspace connection exists and SHALL never fall back silently from a failed App token.

#### Scenario: No Service Account connection

- **WHEN** App access fails and no active PAT connection exists
- **THEN** the system returns unavailable rather than using another identity

### Requirement: Metadata-only API and audit

The system SHALL return only non-secret GitHub metadata and SHALL audit configuration, binding, connection, token, and webhook actions without raw Secrets or tokens.

#### Scenario: Read App configuration

- **WHEN** a caller reads App configuration
- **THEN** the response contains Secret references but no private-key or webhook-secret values

### Requirement: Publication-facing GitHub adapter

The system SHALL provide a publication adapter that, given a Workspace-bound Repository and pinned PR Head, resolves the configured App Installation token or explicit Service Account token and supports listing comments, creating an inline comment, reading PR author/current Head, and creating a Review. The adapter SHALL reject public `github.com` for GHES-only bindings and SHALL NOT expose tokens in responses, logs, or Audit.

#### Scenario: App token failure

- **WHEN** Installation token resolution fails
- **THEN** the adapter returns a sanitized error and does not silently use a Service Account fallback

#### Scenario: Inline comment creation

- **WHEN** the adapter creates a comment for an approved Final Finding
- **THEN** it sends the pinned commit ID, path, line, side, body, and marker to the configured GHES API

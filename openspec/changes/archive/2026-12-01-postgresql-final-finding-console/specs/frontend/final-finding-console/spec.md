# frontend/final-finding-console Specification

## Purpose

Define how the production React console reviews canonical PostgreSQL Final Findings without weakening human approval, optimistic concurrency, or truthful Live/Demo separation.

## ADDED Requirements

### Requirement: Canonical Live Final Findings

The system SHALL load Final Findings for an existing PostgreSQL Review Job in the configured Workspace through the Live Agent Runner client. It SHALL NOT read or mutate legacy SQLite findings when PostgreSQL is configured.

#### Scenario: Live review opens

- **WHEN** a user opens Agent Runner in Live mode with a configured Workspace and Review Job
- **THEN** the Console loads that Job's Final Findings from PostgreSQL
- **AND** displays their canonical status, severity, translations, evidence, and source lineage

#### Scenario: No Review Job exists

- **WHEN** the configured Workspace has no Review Job
- **THEN** the Console displays an actionable empty state
- **AND** does not create a Job or fabricate Findings

### Requirement: Human review mutations

The Live client SHALL support editing Final Finding content, reviewer notes, and translations, and SHALL submit approved, rejected, or request-changes decisions through the canonical API. It SHALL NOT automatically approve or publish Findings.

#### Scenario: Human edits content

- **WHEN** a user saves valid Final Finding edits
- **THEN** the client sends a PATCH with the current ETag
- **AND** displays the backend's updated pending state

#### Scenario: Approval lacks translations

- **WHEN** the backend rejects approval because required translations are missing
- **THEN** the Console displays the structured error
- **AND** does not present the Finding as approved

### Requirement: Optimistic concurrency

Every Final Finding mutation SHALL send the last displayed ETag in `If-Match`. Conflicts and missing preconditions SHALL be shown without silently discarding unsaved edits or overwriting newer server state.

#### Scenario: Stale Final Finding

- **WHEN** the backend returns 409 or 428 for a mutation
- **THEN** the Console reports the conflict and refreshes or offers controlled reapply
- **AND** preserves the user's input until they choose how to proceed

### Requirement: Truthful unavailable and terminal states

The Console SHALL render PostgreSQL RFC 9457 errors, loading, empty, disabled, and terminal states. It SHALL NOT fall back to SQLite, environment values, Demo data, or local persistence after a Live failure.

#### Scenario: Storage unavailable

- **WHEN** the Final Finding API returns 503
- **THEN** the Console shows an unavailable state and retry action
- **AND** does not present cached or Demo Findings as saved PostgreSQL data

#### Scenario: Published Finding

- **WHEN** a Final Finding is publishing or published
- **THEN** editing and decision controls are unavailable
- **AND** the Console explains the terminal state

### Requirement: Demo isolation

Demo mode SHALL retain its existing interactive review and publication experience. Switching between Demo and Live SHALL clear mode-specific state and SHALL NOT mix Demo Findings with PostgreSQL results.

#### Scenario: Switch to Live

- **WHEN** a user switches from Demo to Live
- **THEN** Demo-only pending edits and selections are not submitted to PostgreSQL
- **AND** the next render uses only Live data

# agent-runner/review-task-queue Specification

## ADDED Requirements

### Requirement: Feature-gated Review execution

The system SHALL require the Global Agent Runner master Setting and effective Workspace Review Feature Flag before creating a Review Job. Claim SHALL select only queued Tasks from Workspaces whose current effective Review flag is enabled, and SHALL return no Task when the master is disabled. Job configuration SHALL snapshot effective gate values, sources, and schema versions without changing historical snapshots.

#### Scenario: Review disabled by default

- **WHEN** no flag rows exist and a caller creates a Review Job
- **THEN** creation fails with 403 `feature_flag.review_disabled`
- **AND** no Job or Task is persisted

#### Scenario: Workspace override disables Review

- **WHEN** Global Review is true but a Workspace override is false
- **THEN** that Workspace cannot create or claim Review Tasks
- **AND** other enabled Workspaces remain claimable

#### Scenario: Master disabled

- **WHEN** the Global Agent Runner master is false
- **THEN** Job creation is denied and Claim returns no Task
- **AND** existing read/status APIs remain available

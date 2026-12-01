## ADDED Requirements

### Requirement: Console Job and Worker metadata

The system SHALL expose metadata-only Review Job listing for a Workspace and PostgreSQL Worker pool status without request snapshots, diffs, raw output, credentials, or ciphertext.

#### Scenario: Console opens Workspace queue

- **WHEN** a caller lists Review Jobs for an existing Workspace
- **THEN** the response includes repository and PR metadata, statuses, timestamps, and Final Finding counts
- **AND** excludes immutable request/configuration snapshots and raw output

#### Scenario: Operator inspects Reviewer Pods

- **WHEN** a caller reads Worker status
- **THEN** the response includes Pod identity, lifecycle status, current Task, image version, heartbeat, and pool counts
- **AND** the canonical PostgreSQL route is matched before any legacy SQLite route

# agent-runner/review-task-queue Specification

## Purpose

Defines how Nexa snapshots Review Plans into distributed Review Tasks and coordinates two fixed Reviewer Pods through PostgreSQL. It ensures each Task has reproducible configuration, only one active claimant, bounded retry, and accurate parent state.

## Requirements

### Requirement: Immutable Plan-to-Task snapshots

The system SHALL create one Review Task per Plan Item and SHALL snapshot role, required/order, Worker Profile, Model Profile, Provider, Credential, Prompt, Skill, and runtime policy at Job creation. A selected published Skill snapshot SHALL include bounded UTF-8 contents and per-entry checksums for only its manifest-declared entries after the exact version source-tree checksum is re-verified; Job creation SHALL fail atomically on missing, drifted, unsafe, non-text, or oversized entries.

#### Scenario: Plan changes after Job creation

- **WHEN** a Plan Item or published manifest changes after a Job is created
- **THEN** existing Task snapshots remain unchanged

#### Scenario: Skill source changes after Job creation

- **WHEN** the source tree changes or is removed after the Task snapshot is created
- **THEN** Provider Execution uses the captured immutable entry contents
- **AND** no Reviewer filesystem access to the original source is required

#### Scenario: Skill source drift before Job creation

- **WHEN** the published version source checksum no longer matches at Job creation
- **THEN** Job creation fails atomically and creates no Job or Task

### Requirement: Exact credential snapshot

The system SHALL snapshot the Job creator's active Credential ID/version/owner/Provider/KEK metadata and SHALL reject Job creation when no active matching Credential exists.

#### Scenario: Missing active Credential

- **WHEN** the creator has no active Credential for a Plan Item Provider
- **THEN** Job creation fails atomically and creates no Job or Task

### Requirement: Required-first FIFO claims

The system SHALL claim queued Tasks with `FOR UPDATE SKIP LOCKED`, ordering required Tasks first, then Plan order, retry time, queue time, and ID.

#### Scenario: Two Workers claim concurrently

- **WHEN** two Workers claim at the same time
- **THEN** they receive different Tasks or one receives no Task

### Requirement: One current Task per Worker

The system SHALL prevent a Worker with a current running Task from claiming another Task.

#### Scenario: Busy Worker claims again

- **WHEN** a Worker already has a running Task
- **THEN** the claim returns no Task

### Requirement: Lease and heartbeat

The system SHALL set a bounded Lease on claim and extend it on valid Worker heartbeat.

#### Scenario: Heartbeat from wrong Worker

- **WHEN** a Worker heartbeats a Task claimed by another Worker
- **THEN** the heartbeat is rejected and the Lease is not extended

### Requirement: Expired-Lease recovery

The system SHALL requeue or fail expired running Tasks according to retry budget and SHALL clear stale Worker assignment.

#### Scenario: Lease expires

- **WHEN** a running Task Lease expires
- **THEN** the Reaper records the failed Attempt and applies retry or terminal failure

### Requirement: Durable Attempts and retry

The system SHALL create an Attempt for every claim and SHALL permit at most three automatic transient retries before terminal failure unless a human resets the budget.

#### Scenario: Human retry

- **WHEN** an authorized human retries a failed Task
- **THEN** the Task is requeued with the same snapshot and retry budget reset to three

### Requirement: Parent state derivation

The system SHALL derive Job state from Task states: queued, running, aggregating, completed, failed, or partial_failed.

#### Scenario: Required Task permanently fails

- **WHEN** a required Task exhausts retries
- **THEN** the Job becomes `partial_failed` and no automatic completion occurs

#### Scenario: Optional Task fails

- **WHEN** an Optional Task fails permanently
- **THEN** the Job may still become `aggregating` after required Tasks finish

### Requirement: Metadata-only API and audit

The system SHALL expose Plan/Job/Task/Attempt/queue metadata without Secret values and SHALL audit create/claim/retry/recovery actions.

#### Scenario: Read Task detail

- **WHEN** a caller reads a Task
- **THEN** the response includes snapshot metadata and status but no credential Secret or ciphertext

### Requirement: Review Job PR request metadata

The system SHALL store the pull request number, title, body, repository, base branch, Head SHA, and complete backend-generated diff in the immutable Review Job request snapshot. Title and body MAY be empty when omitted by the caller.

#### Scenario: Synthesis reads PR metadata

- **WHEN** a Review Job is created with PR title and body
- **THEN** later Synthesis reads those exact values from the Job snapshot
- **AND** subsequent caller changes do not alter the snapshot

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

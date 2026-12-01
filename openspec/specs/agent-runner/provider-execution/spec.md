# agent-runner/provider-execution Specification

## Purpose

Defines how a Reviewer Worker turns a claimed Review Task snapshot into validated raw Task Findings using Qoder or Codex. It ensures credentials remain isolated, repository access is read-only, output is structured, heartbeats continue, and completion is atomic.

## Requirements

### Requirement: Owned running Task execution

The system SHALL execute only a Task that is currently running and assigned to the requesting Worker.

#### Scenario: Task owned by another Worker

- **WHEN** a Worker attempts to execute a Task assigned to another Worker
- **THEN** execution returns 409 and no Provider process starts

### Requirement: Exact credential resolution

The system SHALL resolve only the Credential ID/version/owner/Provider/KEK metadata in the Task snapshot and SHALL re-check revocation and expiry before invocation.

#### Scenario: Revoked credential

- **WHEN** the snapshotted Credential is revoked before execution
- **THEN** execution fails permanently and no fallback Credential is used

### Requirement: Temporary Provider Home

The system SHALL create a fresh `0700` Temporary Provider Home for each execution and remove it on success, failure, timeout, or cancellation.

#### Scenario: Provider failure

- **WHEN** the Provider exits with an error
- **THEN** the Temporary Provider Home and its sensitive contents are deleted

### Requirement: Fixed Qoder and Codex adapters

The system SHALL invoke Qoder and Codex with fixed argv, minimal environment, explicit model settings, structured output schema, read-only policy, and process-group timeout.

#### Scenario: Qoder execution

- **WHEN** a Qoder Task executes
- **THEN** only Read/Grep/Glob are allowed and the trusted path guard remains active

#### Scenario: Codex execution without permission profile

- **WHEN** Codex is selected without a trusted repository-read permission profile
- **THEN** execution fails closed with 503 and no CLI process starts

### Requirement: Structured raw Findings

The system SHALL validate Provider output against the structured Review schema and persist accepted output as raw Task Findings with issue type, fingerprint, translations, and source Task lineage.

#### Scenario: Invalid Provider JSON

- **WHEN** Provider output does not match the Review schema
- **THEN** no raw Finding is persisted and the Task fails permanently

### Requirement: Atomic completion

The system SHALL persist raw Task Findings, Attempt success, Task completion, Worker release, and parent-state update in one transaction.

#### Scenario: Finding insert fails

- **WHEN** any raw Finding cannot be persisted
- **THEN** Task completion and Attempt success roll back

### Requirement: Execution heartbeat

The system SHALL renew the Task Lease at the configured heartbeat interval while the Provider process is running.

#### Scenario: Long-running Provider

- **WHEN** execution exceeds the Lease duration but heartbeats continue
- **THEN** the Reaper does not recover the Task

### Requirement: Sanitized failure classification

The system SHALL classify timeout/transport failures as transient and invalid output/authentication/configuration failures as permanent without logging Secret material.

#### Scenario: Provider timeout

- **WHEN** the Provider exceeds its timeout
- **THEN** the process group is terminated, the Temporary Home is removed, and the Task enters transient retry

### Requirement: Metadata-only execution API and audit

The system SHALL expose Worker execution through an authenticated route and SHALL audit Provider/model/Task/Attempt outcomes without prompts, Secret values, or raw Provider diagnostics.

#### Scenario: Execution audit

- **WHEN** a Task execution succeeds or fails
- **THEN** Audit contains IDs, Provider, model, duration, outcome, and sanitized error code only

### Requirement: Published Skill materialization

The system SHALL validate the Task's immutable Skill snapshot and install only its declared entries as native `skills/{name}/SKILL.md` files in the Temporary Provider Home before invoking Qoder or Codex. Materialization SHALL generate deterministic frontmatter, preserve automatic/explicit invocation intent, enforce text/size/path/checksum limits, copy no scripts or arbitrary source files, and fail closed before Provider startup on incomplete or tampered snapshots.

#### Scenario: Automatic Skill execution

- **WHEN** a Task has a published automatic Skill snapshot
- **THEN** the Provider Home contains the declared native Skill with a valid name/description and the snapshotted content
- **AND** no auxiliary source file or executable command is installed

#### Scenario: Incomplete legacy Skill snapshot

- **WHEN** a Task has Skill metadata but no captured declared entries
- **THEN** execution fails with `execution.skill_snapshot_incomplete`
- **AND** no Provider process starts or mutable live source is read

#### Scenario: Tampered Skill content

- **WHEN** a captured entry's bytes do not match its snapshot checksum
- **THEN** execution fails with `execution.skill_snapshot_invalid`
- **AND** the Temporary Provider Home is removed

### Requirement: Pre-invocation Review gate

The system SHALL re-check the Global Agent Runner master Setting and effective Workspace Review Feature Flag immediately before Provider invocation. If either is disabled, execution SHALL fail permanently with a sanitized gate code, start no Provider process, clean the Temporary Provider Home, and retain read access to the Task and raw output history.

#### Scenario: Review disabled after Claim

- **WHEN** a Task is claimed and Review is disabled before execution
- **THEN** no Provider CLI starts
- **AND** the Task fails with `feature_flag.review_disabled`

#### Scenario: Settings unavailable

- **WHEN** effective Feature Flags cannot be resolved
- **THEN** execution fails closed with 503 `feature_gates.unavailable`
- **AND** no default/environment fallback is used

# agent-runner/review-synthesis Specification

## Purpose

Defines how Nexa aggregates raw Review Task outputs into validated, traceable Final Findings using a stronger Provider while preserving human approval and deterministic safety checks.

## Requirements

### Requirement: Eligible immutable Synthesis input

The system SHALL build Synthesis input only for a Review Job whose required Tasks are completed and whose remaining Tasks are terminal. The input SHALL pin Job ID, Head SHA, repository, PR metadata, complete diff, Task metadata, raw Task Findings, deterministic fingerprint clusters, source excerpts, and policy, and SHALL be serialized canonically with a SHA-256 `input_hash`.

#### Scenario: Optional Task failed

- **WHEN** all required Tasks completed and an Optional Task failed
- **THEN** the failed Task is represented by status and omitted from raw Findings
- **AND** the remaining required output may be synthesized

#### Scenario: Required Task failed

- **WHEN** any required Task permanently failed
- **THEN** automatic Synthesis is rejected
- **AND** the Job remains eligible for explicit manual fallback

### Requirement: Pinned Synthesis configuration and Credential

The system SHALL pin the selected Workspace Model Profile, published Prompt Template version, Provider, model parameters, contract version, and Job creator's exact active Provider Credential metadata before invocation. Credentials SHALL be re-checked before every Provider and repair call without fallback to another User, Provider, or version.

#### Scenario: Credential revoked after Run creation

- **WHEN** the snapshotted Credential is revoked before a Provider or repair call
- **THEN** the Run fails permanently and no alternative Credential is used

### Requirement: Pinned repository evidence

The system SHALL accept only a prepared repository under `WORK_ROOT`, verify its Head SHA matches the Job, require a clean worktree, reject escaping symlinks, and build source excerpts only from Git blobs at that Head. The complete diff SHALL remain in the input even when excerpts are present.

#### Scenario: Repository Head mismatch

- **WHEN** the prepared repository Head differs from the Review Job Head SHA
- **THEN** Synthesis fails before Provider invocation

#### Scenario: Dirty repository worktree

- **WHEN** the prepared repository has tracked or untracked changes at the matching Head
- **THEN** Synthesis fails before Provider invocation and no Run is created

### Requirement: Isolated strong Provider execution

The system SHALL invoke Qoder or Codex through the fixed read-only adapters with a fresh `0700` Temporary Provider Home, minimal environment, explicit model, structured output schema, process-group timeout, and the Codex trusted-profile requirement.

#### Scenario: Codex profile missing

- **WHEN** a Codex Synthesis Run starts without a trusted permission profile
- **THEN** it fails closed before the CLI starts

### Requirement: Deterministic output validation

The system SHALL validate the Provider output against contract version 1 and SHALL verify Job/Head identity, exactly one decision per raw Finding, valid source/cluster/target/evidence references, unique Final IDs, source-to-final lineage, valid severity/taxonomy/path/line/side, complete English/Chinese/Korean content, confidence bounds, severity-change rationale, and cross-cluster/new-finding evidence rules.

#### Scenario: Missing source decision

- **WHEN** any raw Task Finding has no decision or more than one decision
- **THEN** validation fails and no Final Finding or source decision is persisted

#### Scenario: Unsupported new finding

- **WHEN** a `synthesis` Final Finding lacks source evidence or is not marked for human review
- **THEN** validation fails

### Requirement: Repair and Provider retry

The system SHALL allow at most one repair call for repairable structured-output validation failures. The repair input SHALL contain the original output and structured validation errors. Provider transient failures SHALL use at most three attempts, with Provider and repair counts tracked separately.

#### Scenario: Repair still invalid

- **WHEN** the single repair output remains invalid
- **THEN** the Run fails without persisting partial Final Findings

### Requirement: Atomic Synthesis persistence

The system SHALL persist accepted Final Findings, source Synthesis Decisions, Run output/hash, validation result, and Job aggregation state in one transaction. Rejected sources SHALL remain in raw storage and validated Run output but SHALL NOT become Final Findings.

#### Scenario: Final Finding insert fails

- **WHEN** any accepted Final Finding cannot be inserted
- **THEN** all Final Findings, source decisions, and Run completion roll back

### Requirement: Failure and manual fallback

The system SHALL mark exhausted or permanent Synthesis failure with a sanitized error and set the Job to `partial_failed`. Raw Task Findings and clusters SHALL remain available. An authorized human MAY enable manual Synthesis, which sets `manual_synthesis=true` and `synthesis_status=manual` without changing raw output.

#### Scenario: Permanent Provider failure

- **WHEN** Synthesis exhausts allowed retries or fails permanently
- **THEN** the Job records `partial_failed` and no strong-model conclusion is presented as accepted

### Requirement: Metadata-only API and audit

The system SHALL expose authenticated control-plane endpoints to start/read Synthesis and SHALL audit Provider, Model, Credential snapshot references, Prompt version, hashes, duration, retry/repair counts, validation outcome, and sanitized error codes without Secret values, full prompts, or raw Provider diagnostics.

#### Scenario: Read Synthesis Run

- **WHEN** a caller reads a Run
- **THEN** the response contains metadata and validated output lineage but no Credential Secret or ciphertext

### Requirement: Feature-gated strong-model Synthesis

The system SHALL require the Global Agent Runner master Setting and effective Workspace Synthesis Feature Flag before strong-model Synthesis input construction or Provider invocation. Disabled or unavailable gate state SHALL fail closed with a sanitized error and create no Run or Final Finding. Manual Final Finding authoring SHALL remain available when the module master is enabled because it does not invoke a Provider.

#### Scenario: Synthesis flag disabled

- **WHEN** a caller starts strong-model Synthesis while the effective Synthesis flag is false
- **THEN** the request returns 403 `feature_flag.synthesis_disabled`
- **AND** no Synthesis Run or Provider call is created

#### Scenario: Manual fallback while strong-model Synthesis disabled

- **WHEN** the module master is enabled but Synthesis is disabled
- **THEN** an authorized human may still enable manual Final Finding authoring
- **AND** no strong-model Provider is invoked

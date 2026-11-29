# agent-runner/review-task-queue Specification

## MODIFIED Requirements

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

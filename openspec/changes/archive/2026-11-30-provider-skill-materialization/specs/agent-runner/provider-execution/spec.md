# agent-runner/provider-execution Specification

## ADDED Requirements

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

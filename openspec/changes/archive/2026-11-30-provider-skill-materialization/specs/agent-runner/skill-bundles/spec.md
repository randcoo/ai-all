# agent-runner/skill-bundles Specification

## MODIFIED Requirements

### Requirement: Published-only Task snapshots

The system SHALL snapshot only published versions and include manifest, checksum, source reference, selected Provider adaptation, and bounded checksummed contents for manifest-declared Skill entries without credentials or executable commands. Each entry SHALL be valid UTF-8 text, at most 64 KiB, with a combined maximum of 1 MiB.

#### Scenario: Codex snapshot

- **WHEN** a Task requests a Codex adaptation from a published Bundle
- **THEN** the snapshot contains the closed Codex adaptation and no Secret or raw CLI flag

#### Scenario: Oversized Skill entry

- **WHEN** a declared entry exceeds the text or size boundary
- **THEN** snapshot creation fails and no Job or Task is persisted

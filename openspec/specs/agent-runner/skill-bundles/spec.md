# agent-runner/skill-bundles Specification

## Purpose

Defines how Nexa verifies, versions, and snapshots local Skill Bundles for Review Tasks. It ensures bundle policy is closed, source paths are confined, Provider adaptations are declarative, and no repository-controlled command or MCP configuration is trusted.

## Requirements

### Requirement: Confined local sources

The system SHALL accept only local source directories inside `NEXA_SKILL_BUNDLE_ROOT` and SHALL reject traversal, absolute escape, and symlinks.

#### Scenario: Path outside root

- **WHEN** a source path resolves outside the configured root
- **THEN** creation fails with `skill_bundle.source_outside_root`
- **AND** no files are read or persisted

#### Scenario: Symlink in source

- **WHEN** a source tree contains a symlink
- **THEN** verification fails closed

### Requirement: Verified skill entries

The system SHALL verify that every declared skill entry exists inside the source tree and is a regular file.

#### Scenario: Missing SKILL.md

- **WHEN** a manifest declares an entry that does not exist
- **THEN** creation fails with `skill_bundle.entry_missing`

### Requirement: Closed Skill Bundle manifests

The system SHALL validate the v1 manifest shape, skill names/entries, tool policy, MCP policy, Provider adaptations, and compatibility metadata.

#### Scenario: Unknown manifest field

- **WHEN** the manifest contains an unknown field or raw CLI flag
- **THEN** validation rejects it

### Requirement: Read-only tool and MCP policy

The system SHALL allow only `Read`, `Grep`, and `Glob`, and SHALL allow only Workspace-approved MCP server references.

#### Scenario: Bash tool

- **WHEN** the tool allowlist contains `Bash`
- **THEN** validation returns `skill_bundle.tool_forbidden`

#### Scenario: Repository MCP trust

- **WHEN** an MCP server uses repository trust
- **THEN** validation returns `skill_bundle.mcp_untrusted`

### Requirement: Closed Provider adaptations

The system SHALL accept only the declared Qoder/Codex adaptation enums and SHALL reject arbitrary commands, flags, URLs, or hooks.

#### Scenario: Unsupported adaptation

- **WHEN** a Provider adaptation includes an unknown enum or command field
- **THEN** validation rejects the manifest

### Requirement: Immutable version publication

The system SHALL keep one published version, archive the previous published version on new publication, and reject content changes to published/archived versions.

#### Scenario: Publish newer version

- **WHEN** a new draft is published
- **THEN** it becomes published and the previous published version becomes archived atomically

### Requirement: Deterministic checksums

The system SHALL compute a canonical manifest checksum and a source-tree checksum over relative paths and file bytes.

#### Scenario: Source file changes

- **WHEN** a verified source file changes
- **THEN** the source-tree checksum changes
- **AND** a new draft must be verified before publication

### Requirement: Optimistic concurrency and audit

The system SHALL require `If-Match` for draft update, publish, archive, and delete, and SHALL record redacted Audit Events.

#### Scenario: Stale publish

- **WHEN** `If-Match` is stale
- **THEN** the system returns 409 and changes nothing

### Requirement: Published-only Task snapshots

The system SHALL snapshot only published versions and include manifest, checksum, source reference, selected Provider adaptation, and bounded checksummed contents for manifest-declared Skill entries without credentials or executable commands. Each entry SHALL be valid UTF-8 text, at most 64 KiB, with a combined maximum of 1 MiB.

#### Scenario: Codex snapshot

- **WHEN** a Task requests a Codex adaptation from a published Bundle
- **THEN** the snapshot contains the closed Codex adaptation and no Secret or raw CLI flag

#### Scenario: Oversized Skill entry

- **WHEN** a declared entry exceeds the text or size boundary
- **THEN** snapshot creation fails and no Job or Task is persisted

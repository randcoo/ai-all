# agent-runner/git-source-skill-bundles Specification

## Purpose

Defines confined, immutable installation of Skill Bundle source trees from credential-free HTTPS/SSH Git repositories without executing repository-controlled commands or weakening existing manifest policy.

## ADDED Requirements

### Requirement: Closed Git source contract

The system SHALL accept Git sources only with an explicit `source_type="git"` and a full 40-character commit `source_ref`, and SHALL reject local/file/ext protocols, URL userinfo, query/fragment, percent-encoding, and option-like input before invoking Git. Destinations SHALL resolve to public addresses unless explicitly allowlisted by the operator, and HTTP redirects SHALL be disabled.

#### Scenario: Mutable or unsafe ref

- **WHEN** a caller supplies a branch name, traversal, option-like ref, or disallowed URI
- **THEN** installation fails with a stable `skill_bundle.git_source_invalid` problem
- **AND** no Git process or filesystem read occurs

### Requirement: Bounded non-interactive Git installation

The system SHALL invoke Git with fixed argv, no shell, disabled hooks, credential helpers, SSH agent, and interactive prompts, a bounded process-group timeout, detached checkout, and exact commit Head verification.

#### Scenario: Repository Head mismatch

- **WHEN** the checked-out Head differs from the requested commit
- **THEN** installation fails closed
- **AND** no bundle version becomes active

### Requirement: Verified atomic source activation

The system SHALL apply existing entry, traversal, symlink, and deterministic tree checksum validation to the checked-out tree and SHALL atomically activate it inside `NEXA_SKILL_BUNDLE_ROOT`.

#### Scenario: Symlink in Git tree

- **WHEN** a checked-out source contains a symlink
- **THEN** verification fails and the temporary tree is removed

### Requirement: Immutable Git version identity

The system SHALL persist the exact commit and source-tree checksum in the version source reference, persist immutable source type/path on each version, and SHALL include that version-level identity in published Task snapshots.

#### Scenario: Publish Git bundle

- **WHEN** a verified Git draft is published and snapshotted
- **THEN** the snapshot identifies the exact commit and tree checksum
- **AND** no URI credential, hook, or executable command is added

### Requirement: Failure cleanup and audit

The system SHALL remove temporary or newly activated source trees when clone, verification, or persistence fails and SHALL record only redacted source metadata on success.

#### Scenario: Database write fails after activation

- **WHEN** persistence fails after source activation
- **THEN** the newly activated tree is removed
- **AND** no partial bundle/version rows remain

# platform/settings-registry Specification

## ADDED Requirements

### Requirement: Authoritative execution enforcement

The system SHALL treat resolved Feature Flags as authoritative for PostgreSQL API and Worker execution, not only Console presentation. Disabled execution SHALL return stable typed errors, Settings storage/validation failure SHALL fail closed, and read/status access SHALL remain available for existing data.

#### Scenario: Console and Worker disagree

- **WHEN** a Feature Flag is disabled in PostgreSQL
- **THEN** direct API/Worker execution is denied even if a client bypasses the Console

#### Scenario: Flag storage unavailable

- **WHEN** an execution path cannot resolve its required flags
- **THEN** it returns 503 `feature_gates.unavailable`
- **AND** it does not use Registry defaults as an availability fallback

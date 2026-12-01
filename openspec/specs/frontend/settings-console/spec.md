# frontend/settings-console Specification

## Purpose

Defines the production Settings Console experience for configuring Nexa modules and Workspaces without weakening the typed, scoped, audited Settings Registry contract.

## Requirements

### Requirement: Grouped administrative navigation

The system SHALL provide a global Settings route with grouped module navigation and a Workspace context selector. It SHALL follow the approved v3 secondary sidebar and full-width vertical card stack, with edits in a focused modal/drawer rather than a permanent blank detail panel.

#### Scenario: Open Settings

- **WHEN** an authenticated user opens Settings
- **THEN** module groups and the active Workspace context are visible
- **AND** the main area displays the selected module's configuration blocks

### Requirement: Effective Setting visibility

The system SHALL list only code-defined Settings and show effective value, source (`workspace`, `global`, or `default`), schema version, scope, and override state.

#### Scenario: Workspace override exists

- **WHEN** a Workspace Setting overrides a Global value
- **THEN** the Console shows the Workspace value and source
- **AND** indicates that a Global override also exists

### Requirement: Typed scoped editing

The system SHALL render editors from Registry definitions, validate supported types before submission, and support Global/Workspace create, update, and delete without creating arbitrary keys.

#### Scenario: Invalid enum

- **WHEN** a user submits an unsupported enum value
- **THEN** the Console shows the field error and does not overwrite the previous effective value

#### Scenario: Delete override

- **WHEN** a user deletes a Workspace override
- **THEN** the Console refreshes the effective value to Global or default
- **AND** does not display a null override as a persisted value

### Requirement: Secret-safe configuration

The system SHALL NOT render or submit Secret plaintext/ciphertext through generic Setting editors. Secret-bearing integrations SHALL link to their metadata-only credential/configuration flows.

#### Scenario: Secret-like field

- **WHEN** a definition or pasted value contains token, password, ciphertext, or private-key material
- **THEN** the Console blocks generic persistence and directs the user to the dedicated Secret flow

### Requirement: Feature Flag administration

The system SHALL display effective Feature Flag state and require a non-empty reason before Global or Workspace enable/disable mutation.

#### Scenario: Missing reason

- **WHEN** a user toggles a Feature Flag without a reason
- **THEN** submission is blocked and the current flag state remains unchanged

### Requirement: Optimistic concurrency

The system SHALL send the current ETag as `If-Match` for Setting and Feature Flag mutations and SHALL handle 428/409 with refresh/reapply guidance while preserving unsaved user input.

#### Scenario: Stale ETag

- **WHEN** another caller changes a Setting before submission
- **THEN** the Console shows a version conflict and offers refresh or copy/reapply actions
- **AND** does not silently overwrite the newer value

### Requirement: Stable error and unavailable states

The system SHALL render RFC 9457 `application/problem+json` details, field errors, loading/empty states, and PostgreSQL Runtime 503 states without falling back to SQLite, environment variables, or local persistence.

#### Scenario: Storage unavailable

- **WHEN** Settings API returns 503
- **THEN** the Console shows an unavailable state and retry action
- **AND** does not present cached values as saved configuration

### Requirement: Snapshot preview

The system SHALL provide a configuration snapshot preview containing effective values, sources, schema versions, resource references, and relevant Feature Flags, and explain that existing Review Jobs keep their immutable snapshots.

#### Scenario: Preview after change

- **WHEN** a user previews configuration after a successful mutation
- **THEN** the preview reflects the new effective state
- **AND** explains that existing Job snapshots are unchanged

### Requirement: Feature-driven navigation

The system SHALL use the menu Setting for Agent Runner visibility and the Global master Setting for module access. Settings and the direct Agent Runner route SHALL remain reachable during bootstrap. Live Final Finding review SHALL use the selected Workspace's canonical PostgreSQL Review Jobs.

#### Scenario: Review execution disabled after Jobs exist

- **WHEN** an operator disables new Review execution while Final Findings already exist
- **THEN** the Agent Runner route still displays those PostgreSQL Final Findings
- **AND** execution controls remain disabled without hiding human review data

#### Scenario: Master module disabled after Jobs exist

- **WHEN** the master feature is disabled while existing Reviews remain stored
- **THEN** the route displays existing Jobs and Findings with a disabled-module notice
- **AND** creation and execution controls remain unavailable

#### Scenario: Optional module disabled

- **WHEN** an optional module Feature Flag is disabled
- **THEN** its navigation entry or function is hidden or disabled according to its definition
- **AND** the core Review route remains reachable

### Requirement: Accessible responsive management UI

The system SHALL support keyboard operation, labeled inputs, visible focus, status announcements, and usable layouts at desktop and narrow viewport widths.

#### Scenario: Keyboard edit

- **WHEN** a keyboard user edits and saves a Setting
- **THEN** focus order and labels identify the field, action, and resulting status
- **AND** no action is available only by pointer gesture

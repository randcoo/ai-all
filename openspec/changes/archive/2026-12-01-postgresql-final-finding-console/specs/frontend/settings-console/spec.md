## MODIFIED Requirements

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

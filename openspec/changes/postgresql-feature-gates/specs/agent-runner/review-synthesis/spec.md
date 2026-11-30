# agent-runner/review-synthesis Specification

## ADDED Requirements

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

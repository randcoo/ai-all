# agent-runner/provider-execution Specification

## ADDED Requirements

### Requirement: Pre-invocation Review gate

The system SHALL re-check the Global Agent Runner master Setting and effective Workspace Review Feature Flag immediately before Provider invocation. If either is disabled, execution SHALL fail permanently with a sanitized gate code, start no Provider process, clean the Temporary Provider Home, and retain read access to the Task and raw output history.

#### Scenario: Review disabled after Claim

- **WHEN** a Task is claimed and Review is disabled before execution
- **THEN** no Provider CLI starts
- **AND** the Task fails with `feature_flag.review_disabled`

#### Scenario: Settings unavailable

- **WHEN** effective Feature Flags cannot be resolved
- **THEN** execution fails closed with 503 `feature_gates.unavailable`
- **AND** no default/environment fallback is used

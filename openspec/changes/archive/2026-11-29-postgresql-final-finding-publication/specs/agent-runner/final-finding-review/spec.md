# agent-runner/final-finding-review Specification

## ADDED Requirements

### Requirement: Publication eligibility and state handoff

The system SHALL keep Final Findings in human-review states until an authenticated publication action explicitly claims an `approved` finding. `publishing` and `published` SHALL remain terminal for editing and review decisions; `failed` SHALL preserve content and lineage for explicit retry.

#### Scenario: Approved finding enters publication

- **WHEN** a Final Finding is successfully claimed for publication
- **THEN** its status becomes `publishing`, its version increments, and its content remains unchanged

#### Scenario: Failed publication retry

- **WHEN** an authorized caller retries a failed Final Finding
- **THEN** the same approved content and source lineage are used and no re-approval is implied

# frontend/remediation-console Specification

## Purpose

Define how the production Console starts and observes findings remediation while preserving Live/Demo parity and truthful error reporting.

## ADDED Requirements

### Requirement: Canonical remediation client

The Live client SHALL call the canonical remediation routes for start, get, and list. The Demo client SHALL implement the same operations with in-memory state so page logic does not fork.

#### Scenario: Live start

- **WHEN** a user starts remediation with required checks
- **THEN** the client sends `POST /review-jobs/{job_id}/remediation` with `required_checks`
- **AND** returns the canonical run payload

#### Scenario: Demo start

- **WHEN** Demo mode starts remediation
- **THEN** the Demo client returns a run with the same shape and a synthetic PR link

### Requirement: Required-check validation

The Console SHALL refuse to start remediation without at least one required check name and SHALL surface that error visibly.

#### Scenario: Empty checks

- **WHEN** a user clears the required checks and presses start
- **THEN** the Console shows an alert explaining that at least one check is required
- **AND** does not call the API

### Requirement: Truthful run state

The Console SHALL render the canonical status, round count, required checks, PR link, and error of each run. It SHALL NOT present a run as merged unless the backend reports `merged`.

#### Scenario: Blocked run

- **WHEN** the backend reports `blocked` with a round-limit error
- **THEN** the Console shows the blocked status and the canonical error text

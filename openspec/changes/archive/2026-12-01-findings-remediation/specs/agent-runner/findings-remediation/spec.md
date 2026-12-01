# agent-runner/findings-remediation Specification

## Purpose

Define how Nexa turns actionable Final Findings on automation-created pull requests into verified fix pull requests without weakening human approval of Findings or letting a human-authored PR opt into automation.

## ADDED Requirements

### Requirement: Automation-created eligibility

The system SHALL only start remediation for Review Jobs whose PR was opened by Nexa. It SHALL derive eligibility from the `nexa/remediation/**` branch prefix or the `<!-- nexa:remediation -->` marker on the PR body, and SHALL NOT accept a client-supplied eligibility flag.

#### Scenario: Human PR is rejected

- **WHEN** a caller starts remediation for a Review Job whose `automation_created` is false
- **THEN** the API returns `409 remediation.not_automation_created`
- **AND** makes no GitHub call

#### Scenario: Remediation PR closes the loop

- **WHEN** the GitHub poller enqueues a Review Job for a PR whose body carries the remediation marker
- **THEN** the persisted Review Job has `automation_created = true`
- **AND** a later remediation round may reference it

### Requirement: Bounded remediation rounds

The system SHALL cap a remediation run at two rounds. It SHALL snapshot each round's actionable Findings and SHALL transition to `blocked` when a second review still reports findings.

#### Scenario: Second review still finds issues

- **WHEN** the remediation PR's Review Job yields actionable Findings on round two
- **THEN** the run becomes `blocked` with error `remediation.round_limit`
- **AND** no further round is queued

#### Scenario: Review passes

- **WHEN** the remediation PR's Review Job yields no actionable Findings
- **THEN** the run becomes `awaiting_checks` with an empty findings snapshot

### Requirement: Exact-head checks and merge

The system SHALL merge only when the remediation PR is open, unmerged, its Head equals the run's Head, its body carries the marker, and every named required check reports `success`.

#### Scenario: Required check failed

- **WHEN** a required check reports a non-success state
- **THEN** the run becomes `blocked` with error `remediation.checks_failed`
- **AND** no merge is attempted

#### Scenario: Merge not confirmed

- **WHEN** GitHub does not confirm the merge
- **THEN** the run becomes `failed` with error `remediation.merge_rejected`
- **AND** the failure is audited

### Requirement: Lease-owned progress

The system SHALL claim runs atomically and SHALL require the owning worker and an unexpired lease for heartbeat, completion, and merge.

#### Scenario: Stale worker completion

- **WHEN** a worker that does not own the lease calls completion
- **THEN** the API returns `409 remediation.lease_invalid`
- **AND** no branch, commit, or Pull Request is created

### Requirement: Path safety

The system SHALL reject remediation file paths that are absolute, contain `..`, contain `.git`, or are not in canonical posix form.

#### Scenario: Path traversal

- **WHEN** a completion payload contains `../escape`
- **THEN** the API returns `400 remediation.path_invalid`
- **AND** no GitHub call is made

# agent-runner/final-finding-review Specification

## Purpose

Defines the human review lifecycle for Final Findings produced by strong-model Synthesis or manual fallback, including traceable source lineage and the mandatory approval gate before later GitHub publication.

## Requirements

### Requirement: Traceable Final Finding metadata

The system SHALL list and read Final Findings with Job, Synthesis Run, severity, issue type, location, content, translations, confidence, review flags, source type, evidence, source decisions, status, version, and ETag. Responses SHALL NOT contain Credential Secret or ciphertext.

#### Scenario: Strong-model Final Finding

- **WHEN** a caller reads a Final Finding produced by Synthesis
- **THEN** its non-rejected raw source Finding IDs, clusters, evidence, and Run lineage are available

### Requirement: Human editing with optimistic concurrency

The system SHALL allow an authorized human to edit a non-terminal Final Finding only when `If-Match` matches its current ETag. Editing SHALL increment its version, reset status to `pending`, and clear stale generated translations until they are regenerated or supplied.

#### Scenario: Stale edit

- **WHEN** `If-Match` does not match the current Final Finding version
- **THEN** the update returns 409 and changes nothing

### Requirement: Human review decisions

The system SHALL allow `approved`, `rejected`, or `request_changes` decisions on non-terminal Final Findings with an optional reviewer note. Decisions SHALL be audited and SHALL NOT publish to GitHub.

#### Scenario: Request changes

- **WHEN** a human requests changes on a Final Finding
- **THEN** its status becomes `changes_requested` and no GitHub Review or Comment is created

### Requirement: Manual Synthesis findings

The system SHALL allow an authorized human to enable manual fallback and create, edit, merge, or reject Final Findings with `source_type=manual`, explicit raw source links, and no Synthesis Run. Raw Task Findings SHALL NOT be relabeled as strong-model conclusions.

#### Scenario: Manual finding creation

- **WHEN** a human creates a Final Finding in manual mode
- **THEN** it starts as `pending` and retains its explicit source links

### Requirement: Approval gate

The system SHALL require an `approved` Final Finding before any later publication workflow may claim it. Synthesis confidence, `needs_human_review=false`, or manual fallback SHALL NOT bypass this gate.

#### Scenario: High-confidence unapproved finding

- **WHEN** a Final Finding has high confidence but is still `pending`
- **THEN** it is ineligible for publication

### Requirement: Terminal state protection

The system SHALL reject edits or decision changes to `publishing`, `published`, or otherwise terminal Final Findings and SHALL preserve existing lineage and Audit history.

#### Scenario: Edit published finding

- **WHEN** a caller attempts to edit a published Final Finding
- **THEN** the request returns 409 and the published content remains unchanged

### Requirement: Metadata-only review API and audit

The system SHALL expose authenticated Final Finding list/read/create/update/decision/manual-fallback endpoints and SHALL audit actor, action, Job/Finding IDs, version, and reviewer note without Secret values or unsafe Provider diagnostics.

#### Scenario: Review audit

- **WHEN** a human approves or edits a Final Finding
- **THEN** Audit identifies the actor and state transition but contains no Credential material

### Requirement: Publication eligibility and state handoff

The system SHALL keep Final Findings in human-review states until an authenticated publication action explicitly claims an `approved` finding. `publishing` and `published` SHALL remain terminal for editing and review decisions; `failed` SHALL preserve content and lineage for explicit retry.

#### Scenario: Approved finding enters publication

- **WHEN** a Final Finding is successfully claimed for publication
- **THEN** its status becomes `publishing`, its version increments, and its content remains unchanged

#### Scenario: Failed publication retry

- **WHEN** an authorized caller retries a failed Final Finding
- **THEN** the same approved content and source lineage are used and no re-approval is implied

# agent-runner/final-finding-publication Specification

## Purpose

Defines how Nexa publishes human-approved PostgreSQL Final Findings to the originating GitHub Enterprise pull request and submits Request changes without duplicate comments or credential exposure.

## ADDED Requirements

### Requirement: Approved-only atomic publication claim

The system SHALL claim only `approved` Final Findings for publication, using a row lock and status transition to `publishing` before any GitHub call. Each claim SHALL create a durable `finding_publication_attempts` row with attempt number, pinned Job Head SHA, and start time.

#### Scenario: Pending finding is ineligible

- **WHEN** batch publication selects a pending, rejected, or changes_requested Final Finding
- **THEN** that finding is not claimed and no GitHub request is made

#### Scenario: Two publishers race

- **WHEN** two callers attempt to publish the same approved Final Finding concurrently
- **THEN** only one Attempt is created and only one GitHub publication can occur

### Requirement: GHES publication identity

The system SHALL resolve GitHub access through the Workspace's active primary GitHub App Installation or explicitly configured Service Account connection. App token failure SHALL NOT silently switch identity. Secret values SHALL remain confined to the GitHub client boundary.

#### Scenario: No active binding

- **WHEN** a Final Finding's Workspace has no active GitHub connection for its Repository
- **THEN** publication fails with a sanitized configuration error and no Secret is returned

#### Scenario: Cross-enterprise Installation

- **WHEN** a Repository and its Installation belong to different GHES Enterprise instances
- **THEN** publication fails before token issuance or HTTP requests

#### Scenario: Production Secret reference

- **WHEN** a configured `env://` or `file://` Secret reference is unavailable
- **THEN** token issuance fails closed with 503 and no fallback identity is used

### Requirement: Pinned inline publication

The system SHALL publish an inline comment to the originating Repository and PR using the pinned Head SHA, repository-relative path, positive line, and LEFT/RIGHT side. The system SHALL NOT substitute the current PR Head after the Job was created.

#### Scenario: PR Head advanced

- **WHEN** the live PR Head differs from the Final Finding's Job Head SHA
- **THEN** publication fails before posting and requires an explicit retry after review

### Requirement: Multilingual concise Markdown

The system SHALL support `en`, `zh`, and `ko` publication and SHALL use the selected Final Finding title/body/suggestion without redundant location metadata. Severity SHALL remain visually distinguishable and the comment SHALL contain the stable Nexa publication marker.

#### Scenario: Missing selected translation

- **WHEN** a caller selects `zh` or `ko` and the approved Final Finding lacks that translation
- **THEN** publication returns 409 and does not fall back silently to English

### Requirement: Idempotent publication

The system SHALL derive a deterministic marker from Final Finding ID, Job Head SHA, and publication language. Before posting, it SHALL check for an existing marker by exact full-line matching and exhaustive pagination until an empty or repeated page; after a successful API response, it SHALL persist GitHub comment ID/URL. Retrying the same marker SHALL return the existing publication rather than create a duplicate.

#### Scenario: Response lost after GitHub accepted comment

- **WHEN** the API response is lost and the finding is retried
- **THEN** marker preflight recovers the existing comment or fails safely without creating a second comment

### Requirement: Publication state and retry

The system SHALL transition a finding to `published` only after GitHub confirms the comment, and to `failed` with a sanitized error when publication fails. `failed` findings SHALL be retryable through an authenticated endpoint that creates a new Attempt; `published` findings SHALL NOT be republished.

#### Scenario: GitHub rejects comment

- **WHEN** GitHub returns an error
- **THEN** the Attempt records failure, the finding becomes `failed`, and no success ID/URL is stored

### Requirement: Request changes aggregation

The system SHALL submit one GitHub Review from the Job's `changes_requested` Final Findings, using the pinned Head SHA and selected language. For a self-authored PR, it SHALL fall back to a `COMMENT` Review and return the fallback reason.

#### Scenario: Self-authored request changes

- **WHEN** the PR author is the authenticated GitHub user
- **THEN** Nexa submits `COMMENT` instead of `REQUEST_CHANGES` and reports `self_authored_comment`

#### Scenario: No changes requested

- **WHEN** a Job has no `changes_requested` Final Findings
- **THEN** the endpoint returns 409 and sends no GitHub Review

### Requirement: Metadata-only API and audit

The system SHALL expose authenticated single/batch publish, retry-failed, publication status, and Request changes endpoints. Responses and Audit SHALL contain IDs, state, language, attempt/error codes, and GitHub URLs but no token, Secret, ciphertext, or raw Provider diagnostics.

#### Scenario: Publication audit

- **WHEN** a publication is claimed, succeeds, or fails
- **THEN** Audit identifies the actor, Final Finding, Job, Attempt, language, outcome, sanitized error code, and GitHub URL when available

#### Scenario: Stale Attempt recovery

- **WHEN** a publishing Attempt exceeds the recovery window and holds no active publication advisory lock
- **THEN** an authenticated recovery endpoint marks it failed and makes the Finding eligible for explicit retry

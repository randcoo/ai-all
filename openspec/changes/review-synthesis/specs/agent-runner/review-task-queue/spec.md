# agent-runner/review-task-queue Specification

## ADDED Requirements

### Requirement: Review Job PR request metadata

The system SHALL store the pull request number, title, body, repository, base branch, Head SHA, and complete backend-generated diff in the immutable Review Job request snapshot. Title and body MAY be empty when omitted by the caller.

#### Scenario: Synthesis reads PR metadata

- **WHEN** a Review Job is created with PR title and body
- **THEN** later Synthesis reads those exact values from the Job snapshot
- **AND** subsequent caller changes do not alter the snapshot

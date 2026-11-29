# integrations/github-app-routing Specification

## ADDED Requirements

### Requirement: Publication-facing GitHub adapter

The system SHALL provide a publication adapter that, given a Workspace-bound Repository and pinned PR Head, resolves the configured App Installation token or explicit Service Account token and supports listing comments, creating an inline comment, reading PR author/current Head, and creating a Review. The adapter SHALL reject public `github.com` for GHES-only bindings and SHALL NOT expose tokens in responses, logs, or Audit.

#### Scenario: App token failure

- **WHEN** Installation token resolution fails
- **THEN** the adapter returns a sanitized error and does not silently use a Service Account fallback

#### Scenario: Inline comment creation

- **WHEN** the adapter creates a comment for an approved Final Finding
- **THEN** it sends the pinned commit ID, path, line, side, body, and marker to the configured GHES API

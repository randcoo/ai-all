# platform/audit-events Specification

## Purpose

Defines bounded, Owner-authorized investigation, CSV export, and retention operations for Nexa's append-only Audit Events without exposing Secret material or weakening PostgreSQL role separation.

## ADDED Requirements

### Requirement: Cursor-paginated Audit queries

The system SHALL list Audit Events in stable `(created_at DESC, id DESC)` order using an opaque cursor and SHALL support Workspace, actor, action, target, security-class, and created-time filters.

#### Scenario: Stable next page

- **WHEN** a caller follows a returned cursor with identical filters
- **THEN** the next page continues after the previous row without duplication
- **AND** invalid or malformed cursors return 400

### Requirement: Authorized Audit detail

The system SHALL return one Audit Event by ID to an authenticated Owner and SHALL return 404 for missing events.

#### Scenario: Inspect configuration change

- **WHEN** an Owner requests an event detail
- **THEN** the response includes actor, action, target, redacted changes, metadata, security class, and timestamp
- **AND** Secret plaintext, ciphertext, tokens, headers, and environment dumps are absent

### Requirement: Durable bounded CSV export

The system SHALL create a durable CSV export request with status, row count, filters, and download metadata and SHALL cap each export at 5,000 matching events.

#### Scenario: Export filtered events

- **WHEN** an Owner exports a filtered event set
- **THEN** the API returns 202 and an export resource
- **AND** the CSV is downloadable by export ID
- **AND** cells are escaped against CSV and spreadsheet formula injection

### Requirement: Bounded retention purge

The system SHALL purge expired Audit Events in bounded batches through the dedicated Retention role, using the configured standard retention and a 365-day security default.

#### Scenario: Purge expired standard events

- **WHEN** an Owner requests purge with a valid Retention DSN
- **THEN** at most the requested bounded batch of expired standard events is deleted
- **AND** a redacted `audit.purged` event records class, cutoff, and deleted count
- **AND** Runtime credentials cannot delete Audit Events

#### Scenario: Retention unavailable

- **WHEN** the Retention DSN is missing or storage is unavailable
- **THEN** purge returns 503
- **AND** the system does not fall back to Runtime DELETE or local state

### Requirement: Audit problem details

The system SHALL return RFC 9457 `application/problem+json` for invalid filters/cursors, missing resources, forbidden access, and unavailable storage.

#### Scenario: Invalid cursor

- **WHEN** a caller supplies a malformed cursor
- **THEN** the response is 400 with a stable `audit.cursor_invalid` code
- **AND** no event data is returned

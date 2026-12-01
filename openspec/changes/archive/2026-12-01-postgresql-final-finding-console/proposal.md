# Change: PostgreSQL Final Finding Console

## Why

The production React console still drives the legacy SQLite review lifecycle for Live mode even though PostgreSQL Review Jobs, Synthesis, human-reviewed Final Findings, and publication are implemented. A user can therefore see Demo data or stale review records instead of the platform's canonical human-approval workflow.

## What Changes

- Add a production PostgreSQL Final Finding client and typed domain models.
- Select an existing PostgreSQL Review Job in the configured Workspace and load its Final Findings.
- Reuse the existing Findings experience for editing, multilingual review, approval/rejection/change requests, and source lineage.
- Send ETags with every Final Finding mutation and recover visibly from conflicts, validation errors, terminal states, and storage outages.
- Keep Demo mode functional and never fall back from PostgreSQL failures to SQLite or local persistence.
- Document the Live bootstrap and acceptance flow.

## Capabilities

### New Capabilities

- `frontend/final-finding-console`: Production React integration with canonical PostgreSQL Final Findings and optimistic concurrency.

### Modified Capabilities

- `frontend/settings-console`: Clarify that Workspace configuration is the context for canonical Final Finding review.

## Impact

- Frontend Agent Runner API abstraction, types, state, and Findings interactions.
- Frontend unit, integration, and browser tests.
- Documentation and OpenSpec artifacts.
- No backend publication or approval semantics change; GitHub publication still requires explicit human approval.

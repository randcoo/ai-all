# Design: Settings Console

## Context

The Settings Registry already provides code-defined definitions, typed validation, Global/Workspace precedence, ETags, Feature Flags, snapshots, RFC 9457 errors, and audit. The Console needs a production administrative surface that exposes those contracts without duplicating backend rules or persisting Secret values. The approved Settings v3 direction calls for global Settings navigation, dense module blocks, Workspace context, and better use of the detail area.

## Goals / Non-Goals

**Goals**

- Make Global and Workspace configuration understandable and operable.
- Preserve backend validation, optimistic concurrency, and failure semantics in the UI.
- Connect module visibility and setup flows to effective Feature Flags.
- Provide accessible, responsive, testable interactions.

**Non-Goals**

- New Setting keys, client-side persistence, backend role changes, Secret storage, automatic migration, or replacement of dedicated credential/GitHub/model/Prompt/Skill management APIs.
- A second nested Settings page or a prototype-only shell.

## Decisions

### 1. Approved v3 Console with a scope spine

The existing application shell gains a global Settings entry. The route follows the approved v3 system: platform sidebar, persistent 232px secondary module rail, and one vertical stack of full-width Settings list cards. There are no top module tabs, bento spans, uneven grids, or permanent detail panel. Edit opens a focus-managed 560px modal/drawer while the list remains visible.

The signature element is a compact scope spine in each row: `Default → Global → Workspace`, with the effective source highlighted and the current ETag shown as a short fingerprint. It makes precedence and concurrency tangible without adding a separate detail panel.

Alternatives considered:

1. **Definition-driven Console (selected):** one reusable Settings/Flag editor model covers all Registry keys and minimizes drift.
2. **Bespoke page per module:** rejected for initial delivery because it duplicates scope, ETag, error, and audit behavior.
3. **Keep prototype-only Settings:** rejected because it is not connected to production APIs or navigation.

### 2. API and state seam

Extend the shared API client with definitions, effective values, mutations, deletes, flags, and snapshots. A Settings module owns loading, selected Workspace/scope, dirty drafts, ETags, mutation status, conflict recovery, and problem details. Backend responses remain authoritative; local state is only an unsaved draft and is discarded on workspace/scope change with confirmation.

### 3. Definition-driven editors

Render text, number, boolean, enum, and structured non-Secret values from Registry metadata. Validate obvious client-side constraints for feedback, but rely on server validation for persistence. Secret-like fields and values are blocked with a dedicated-flow link. Unknown keys are never submitted.

### 4. Concurrency and errors

Every mutation includes the latest ETag. A 428/409 opens a conflict panel with refresh and copy/reapply choices. RFC 9457 field errors map to inputs; 401/403/404/409/422/428/503 remain distinguishable. No error path falls back to local storage or claims a save succeeded.

### 5. Feature Flags and navigation

`platform.ui.menu.agent_runner.visible` controls the Agent Runner menu entry. `platform.feature.agent_runner.enabled` is the Global master Setting; capability Feature Flags such as `agent_runner.review.enabled` control functions inside the module. Settings and the direct Agent Runner route remain reachable during bootstrap; when the master feature is disabled, Review shows a setup gate instead of executing. Optional modules can be hidden/disabled by definition without trapping users outside Settings.

### 6. Snapshot preview

The snapshot action calls the backend and displays effective values, sources, schema versions, references, and flags. The UI explains immutable Review Job snapshots and never implies retroactive changes to existing Jobs.

## Data Flow

```mermaid
flowchart LR
    Nav[Global Settings navigation] --> Context[Workspace + scope]
    Context --> Definitions[Registry definitions]
    Definitions --> Editors[Typed Setting / Flag editors]
    Editors -->|If-Match| API[Settings API]
    API -->|ETag + effective value| Editors
    API -->|428/409| Conflict[Refresh / reapply]
    API -->|problem+json| Errors[Field + status errors]
    Definitions --> Snapshot[Snapshot preview]
    API --> Flags[Effective Feature Flags]
    Flags --> Menu[Module visibility]
```

## Verification

- Unit/component tests for definition rendering, scope/source display, typed validation, Secret rejection, flag reasons, ETag headers, conflict recovery, problem details, snapshots, and navigation visibility.
- TypeScript build and Vitest regression.
- Playwright golden path: select Workspace, edit Setting, stale conflict, toggle Flag with reason, preview snapshot, narrow viewport/keyboard smoke.
- Live backend acceptance with PostgreSQL Runtime; 503/unavailable behavior is tested without presenting a false saved state.

## Risks / Trade-offs

- **Registry growth:** definition-driven forms reduce per-key frontend work but require clear metadata for complex types.
- **Draft loss:** workspace/scope switches require explicit confirmation; no hidden local persistence.
- **Feature Flag startup:** unavailable flags must not make the entire Console unreachable; show a bounded setup/error state.
- **Secret confusion:** generic Settings must remain metadata-only even when a dedicated integration supports Secret references.

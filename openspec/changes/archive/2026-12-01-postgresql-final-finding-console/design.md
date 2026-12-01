# Design: PostgreSQL Final Finding Console

## Context

PostgreSQL is canonical whenever `DATABASE_URL` is configured. Final Findings already expose list/get/patch/decision/manual-create routes with strong ETags. Live mode must use those routes rather than the legacy SQLite finding lifecycle.

## Decisions

1. **One domain adapter.** Keep the existing Findings presentation and Demo adapter. Extend the Live adapter with canonical Final Finding operations and explicit job selection.
2. **No implicit migration or fallback.** A PostgreSQL failure renders an unavailable/error state. It never reads SQLite, seeds local data, or claims a mutation succeeded.
3. **Human approval remains the boundary.** Editing resets a Finding to pending through the backend. Approval still requires complete translations. Publication remains a separate human action and is not broadened into this change unless already exposed by the Live adapter.
4. **Concurrency is visible.** Every mutation sends the displayed ETag. A 409/428 refreshes state and offers controlled retry/reapply instead of silently overwriting.
5. **Workspace context is explicit.** Live review uses the configured Workspace and an existing Review Job. Bootstrap errors explain missing configuration or missing Jobs without inventing data.

## Data flow

```mermaid
flowchart LR
  UI[Findings UI] --> Adapter[Agent Runner API adapter]
  Adapter -->|GET jobs/final findings| API[FastAPI]
  Adapter -->|PATCH or decision + If-Match| API
  API --> DB[(PostgreSQL ai_factory)]
  UI -->|approved only| Publish[Existing publication action]
```

## Verification

- Client tests assert canonical routes, request bodies, `If-Match`, and RFC 9457 errors.
- UI tests cover loading, empty, conflict, disabled/terminal, and approval states.
- Playwright exercises a real PostgreSQL-backed API through the production UI.
- Existing backend publication and approval suites remain unchanged and green.

## Risks

- No existing Review Job may be available in a fresh Workspace; the UI must provide a clear empty/bootstrap state.
- Legacy SQLite API shapes differ from Final Finding shapes; adaptation belongs at the client seam, not in components.
- Live browser acceptance must not use Demo mode or fabricated Provider results as evidence.

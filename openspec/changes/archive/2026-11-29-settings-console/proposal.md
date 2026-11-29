# Change: Settings Console

## Why

Nexa already has a typed, audited Settings Registry API, but the production Console does not yet provide the global administrative experience required to configure modules, Workspaces, repositories, models, Prompts, Skills, GitHub connections, and Feature Flags. The current nested Settings interaction also underuses the detail workspace and does not expose effective-value precedence or optimistic-concurrency conflicts clearly.

## What Changes

- Add a global Settings Console route with approved v3 secondary module navigation, Workspace context, full-width list cards, focused edit modal, and responsive behavior.
- List code-defined Settings and Feature Flags with effective value/source, schema version, scope, enabled state, and clear Global vs Workspace override indicators.
- Add typed editors for supported Setting types, Global/Workspace create/update/delete, and Feature Flag enable/disable with mandatory reason.
- Send ETags as `If-Match`, surface 428/409 conflicts with refresh/reapply guidance, and render RFC 9457 field errors without losing the user's draft.
- Route Secret material to Provider Credential/App configuration flows and explicitly reject plaintext Secret fields in generic Settings.
- Provide configuration snapshot preview and explain that existing Review Jobs keep their immutable snapshots.
- Drive menu/function visibility from effective Feature Flags while keeping core Review usable during setup.
- Add Vitest/Testing Library and Playwright coverage plus browser acceptance against the live backend.

## Capabilities

### New Capabilities

- `frontend/settings-console`: navigation, scoped configuration, typed editing, Feature Flags, concurrency/error UX, snapshot preview, accessibility, and responsive layout.

### Modified Capabilities

- None. The existing `platform/settings-registry` HTTP and persistence contracts remain authoritative.

## Impact

- Extends the React/TypeScript Console, shared API client, navigation model, design system, and frontend tests.
- Uses existing Settings, Provider Credential, Model Profile, Prompt Template, Skill Bundle, and GitHub App APIs; no backend schema migration or new service is introduced.
- Secret values remain outside generic Settings and are never rendered from metadata-only APIs.
- Real mutation acceptance requires PostgreSQL Runtime storage and valid API credentials; unavailable storage must remain a visible 503 state rather than a local-only fallback.

Primary reference: [Settings Registry canonical spec](../../../specs/platform/settings-registry/spec.md) and the approved Settings v3 interaction direction.

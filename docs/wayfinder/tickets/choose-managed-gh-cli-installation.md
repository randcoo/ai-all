---
title: "Choose managed gh CLI installation state machine and API"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-settings-resource-model
---

## Question

What exact Tool Installation records, states, API operations, concurrency rules, verification steps, log retention, auto-update policy, and rollback behavior should the managed gh CLI runtime use? Decide how `/data/tools` activation, image fallback, failed installs, and Settings status are represented without introducing arbitrary script execution or distributed coordination.

## Resolution

The managed gh CLI design is resolved as follows:

- The binary pool is global, but each User has an independent preference for enablement, preferred succeeded version, and auto-update. Requests resolve User identity from authentication context.
- `tool_runtimes`, `tool_installations`, `tool_installation_events`, and `user_tool_preferences` store runtime state, history, phase logs, and user choices.
- Installation status is `queued/running/succeeded/failed` with a `download/verify/extract/activate/self_check` phase. Runtime status is `image_fallback/active/updating/degraded`.
- Owner/Admin performs global install/update/retry/rollback; each User manages only their own preference.
- A partial unique index prevents more than one active Installation per tool; concurrent requests return 409. No distributed lock is introduced.
- Only official approved releases are accepted, with HTTPS, checksum/signature verification, safe extraction, non-root execution, atomic activation, and `gh --version` self-check.
- Authentication is checked separately and does not block tool installation.
- Phase logs are append-only, sanitized, retained for 90 days by default, and exposed through admin APIs.
- Active plus two successful versions are retained; active and user-preferred versions are never auto-deleted.
- Auto-update is manual-by-default, User-opt-in, globally policy-controlled, patch-only, and mutually exclusive with manual Installation operations.
- Rollback creates a new Installation targeting a previous succeeded version and performs the same self-check.
- `/data/tools/gh/versions/<version>` plus an atomic `current` symlink is used; the image binary remains the verified fallback.

Full design: [Managed gh CLI Runtime and User Preference Design](../assets/managed-gh-cli-runtime-design.md).

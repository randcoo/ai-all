# Proposal

## Why

Nexa needs a webhook-first GitHub Enterprise Server integration with explicit Workspace/repository routing, signed delivery deduplication, stale-SHA protection, and an optional Service Account PAT fallback. The PostgreSQL baseline already has the required tables; this change adds safe behavior and adapter seams without storing raw App secrets.

## What Changes

- Add one configurable GHES Enterprise Instance and Internal GitHub App configuration using Secret references only.
- Add Installation records, Workspace bindings, primary-binding rules, and Repository registrations.
- Add a GitHub client seam for Installation tokens and PAT validation; unavailable real adapters fail with 503.
- Add raw-body HMAC-SHA256 webhook verification, delivery-ID deduplication, event persistence, and Workspace routing.
- Add stale-SHA protection using PR event timestamps and stored PR state.
- Add default-off Service Account PAT/read-only fallback with explicit Workspace ownership.
- Add metadata-only HTTP routes, health/status views, and redacted Audit Events.
- Do not add public `github.com`, multi-enterprise routing, raw Secret storage, automatic Review creation, or real external GitHub calls without credentials.

## Capabilities

### New Capabilities

- `integrations/github-app-routing`: GHES Internal App configuration, Installation/Workspace/repository routing, signed webhook processing, stale-SHA protection, and Service Account fallback.

### Modified Capabilities

None.

## Impact

- New backend GitHub integration module, webhook route, client/Secret resolver seams, and tests.
- Reuses `integrations.github_*`, `agent_runner.repositories`, `agent_runner.github_pr_state`, `platform.workspaces`, and `platform.audit_events`.
- Requires `DATABASE_URL`; real token/PAT operations require configured adapters and Secrets.
- No schema migration, frontend UI, Review execution, or publication behavior is included.
- Primary reference: [GitHub App routing design](../../../../docs/wayfinder/assets/github-app-routing-design.md).

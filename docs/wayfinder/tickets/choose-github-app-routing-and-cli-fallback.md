---
title: "Choose GitHub App routing and CLI fallback"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
  - research-github-app-installation-and-webhooks
---

## Question

How should GitHub App installations map to Workspaces and Repositories, how should one global webhook endpoint route events, and when should optional GitHub CLI synchronization supplement missing data? Decide installation states, repository selection, event idempotency, reconnect/revocation behavior, and failure visibility in Settings.

## Resolution

The GHES routing and fallback model is resolved as follows:

- One configurable GitHub Enterprise Server instance; no public `github.com` dependency.
- Internal/Private GitHub App installed by enterprise administrators; one global webhook endpoint.
- Installation states are pending/active/suspended/deleted/error with Audit on every transition.
- Installations bind to Workspaces many-to-many; repositories are explicitly selected and store immutable GitHub IDs.
- App mode, Workspace Service Account PAT fallback, and Read Only mode are explicit; PAT fallback is default-off.
- PR opened/reopened/synchronize/ready_for_review events create Jobs; edited is optional; stale Head SHA events are ignored.
- Webhooks verify HMAC before parsing, deduplicate by Delivery ID, acknowledge within 10 seconds, and fetch current PR state before queueing.
- Fork PRs route by base repository and Installation and fetch `refs/pull/<n>/head`.
- Suspend/delete stops new work and sync; running work may finish but cannot publish; history remains.
- CLI sync is manual by default, optional low-frequency, and uses Installation Token or Workspace Service Account identity on the GHES host.
- App private key/webhook secret stay in deployment Secrets; PAT and Installation Token are encrypted or referenced, never returned.
- Settings exposes lifecycle, last sync/error, failure count, Retry, repository state, and recent webhook deliveries.

Full design: [GitHub App Routing and CLI Fallback Design](../assets/github-app-routing-design.md).

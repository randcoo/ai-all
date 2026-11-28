---
title: "Choose GitHub App routing and CLI fallback"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
  - research-github-app-installation-and-webhooks
---

## Question

How should GitHub App installations map to Workspaces and Repositories, how should one global webhook endpoint route events, and when should optional GitHub CLI synchronization supplement missing data? Decide installation states, repository selection, event idempotency, reconnect/revocation behavior, and failure visibility in Settings.

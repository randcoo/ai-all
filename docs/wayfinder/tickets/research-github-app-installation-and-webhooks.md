---
title: "Research GitHub App installation and webhook operations"
label: wayfinder:research
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by: []
---

## Question

What current GitHub App APIs, permissions, events, installation lifecycle callbacks, webhook verification rules, and repository-access patterns are required for a multi-Workspace Nexa integration where Webhooks are primary and GitHub CLI is supplemental? Capture authoritative source links and implementation constraints.

## Resolution

Research completed and captured in [GitHub App installation and webhook findings](../assets/github-app-research.md).

Key facts:

- Use Contents: read, Pull requests: read/write, and Metadata: read.
- Subscribe to `pull_request`; installation lifecycle events are delivered automatically.
- Authenticate with app JWT and one-hour installation access tokens.
- Verify webhook HMAC over raw bytes and persist `X-GitHub-Delivery` for at-least-once deduplication.
- Route by verified installation and repository IDs, then authorize the Nexa Workspace mapping.
- Acknowledge webhooks within 10 seconds and process asynchronously.
- `gh` CLI remains supplemental and does not replace App lifecycle, signature verification, or Workspace authorization.

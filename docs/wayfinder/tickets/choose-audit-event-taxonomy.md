---
title: "Choose audit event taxonomy and retention"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-settings-resource-model
---

## Question

Which Settings, credential, GitHub, Worker, Prompt, Skill, and migration actions must produce audit events in the first version? Decide event names, actor fields, before/after metadata, Secret redaction, Workspace scoping, retention defaults, and query/API needs.

## Resolution

The first-version Audit model is resolved as follows:

- Audit covers Settings/Feature Flags, Credentials, GitHub bindings, Review configuration, Worker controls, Review execution, publication/Request changes, and database migrations.
- Reads, page views, queue polls, and Worker heartbeats are excluded.
- Event names use `<domain>.<entity>.<action>`.
- Events record actor type/User, auth method, request ID, optional source context, target, redacted before/after changes, metadata, security class, and timestamp.
- Secret plaintext, ciphertext, tokens, headers, and environment dumps are never stored.
- Workspace ID is nullable only for global events; queries enforce Workspace authorization.
- Critical configuration/security changes write Audit in the same transaction as the business change.
- Standard events retain for 90 days; security events retain for 365 days by default.
- The API provides cursor pagination, filters, detail, and CSV export under `/api/platform/v1/audit-events`.
- The table is append-only with targeted composite indexes; monthly partitioning is deferred.

Full design: [Nexa Audit Event Design](../assets/audit-event-design.md).

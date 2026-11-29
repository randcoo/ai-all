---
title: "Choose SQLite cutover verification and rollback runbook"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

What exact checks and operator steps must surround the one-time SQLite-to-PostgreSQL import and `DATABASE_URL` cutover? Decide backup format, dry-run behavior, ID/timestamp preservation, running/publishing recovery, count and foreign-key verification, smoke tests, rollback trigger, and post-cutover SQLite handling.

## Resolution

Closed as out of scope. The project is still early development with only a few test PR reviews, so the PostgreSQL schema is greenfield. No SQLite Job, Finding, polling, or idempotency data will be imported, and no `migration_stage` schema or legacy Task will be created. Existing test PRs can be reviewed again against PostgreSQL.

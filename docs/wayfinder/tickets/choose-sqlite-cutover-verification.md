---
title: "Choose SQLite cutover verification and rollback runbook"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

What exact checks and operator steps must surround the one-time SQLite-to-PostgreSQL import and `DATABASE_URL` cutover? Decide backup format, dry-run behavior, ID/timestamp preservation, running/publishing recovery, count and foreign-key verification, smoke tests, rollback trigger, and post-cutover SQLite handling.

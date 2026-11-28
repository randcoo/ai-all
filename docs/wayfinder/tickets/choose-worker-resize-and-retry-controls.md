---
title: "Choose Worker resize and retry controls"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-postgresql-queue-semantics
---

## Question

What exact controls should Settings expose for the bounded Worker pool in the single-Pod MVP? Decide min/max thread counts, runtime resize behavior, graceful pause/drain, busy-worker handling, status display, retry/backoff controls, and the safeguards that avoid unnecessary concurrency complexity.

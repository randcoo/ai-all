---
title: "Choose PostgreSQL queue semantics for the single-Pod MVP"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

How should Review Jobs and publication work be claimed, retried, recovered, and observed in PostgreSQL while keeping the first release single Pod with two Worker threads? Decide the use of `FOR UPDATE SKIP LOCKED`, attempt limits, backoff, stale running recovery, publication claim behavior, and the minimum state needed for safe Worker resize.

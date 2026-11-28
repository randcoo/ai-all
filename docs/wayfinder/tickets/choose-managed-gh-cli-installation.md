---
title: "Choose managed gh CLI installation state machine and API"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - choose-settings-resource-model
---

## Question

What exact Tool Installation records, states, API operations, concurrency rules, verification steps, log retention, auto-update policy, and rollback behavior should the managed gh CLI runtime use? Decide how `/data/tools` activation, image fallback, failed installs, and Settings status are represented without introducing arbitrary script execution or distributed coordination.

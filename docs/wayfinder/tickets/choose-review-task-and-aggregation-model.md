---
title: "Choose Review Task and aggregation data model"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-worker-resize-and-retry-controls
---

## Question

What exact PostgreSQL model should represent Review Jobs, specialized Review Tasks, raw Task Findings, Final Findings, source lineage, required/optional Tasks, Task leases, and aggregation status? Decide table boundaries, fingerprints, duplicate handling, parent status transitions, and legacy Job mapping.

## Resolution

The Review Task and aggregation model is resolved as follows:

- `review_plans` and `review_plan_items` define Workspace-configurable reviewer roles, models, prompts, skills, required flags, and order.
- Review Jobs snapshot Plan Items into immutable Review Tasks; Task configuration cannot be edited in place.
- Required Tasks schedule before Optional Tasks, then by Plan order and FIFO. Two Reviewer Pods may execute different Tasks concurrently.
- Parent Job status is persisted and derived through Task/Coordinator transactions: queued → running → aggregating → completed/failed/partial_failed.
- Raw `review_task_findings` and human-facing `findings` are separate tables; raw findings are never published directly.
- `issue_catalog` is an extensible reference table, not an ENUM.
- Fingerprints cluster related opinions by normalized path/line/side/issue type; shared fingerprints do not auto-merge. Strong-model Synthesis decides accepted/merged/rewritten/rejected/needs-human-review.
- `finding_sources` records Final Finding lineage to one or more Task Findings and the Synthesis decision.
- Each Synthesis attempt is a `review_synthesis_runs` row with immutable input/output snapshots; only one run per Job may be running.
- Optional Task failure is recorded but does not block Synthesis; Required Task failure produces partial_failed and blocks automatic completion.
- Human Task retry reuses the immutable Task snapshot and resets the retry budget to three.
- No SQLite data migration or legacy Task mapping is designed; PostgreSQL is greenfield.

Full design: [Review Task and Aggregation Data Model](../assets/review-task-aggregation-model.md).

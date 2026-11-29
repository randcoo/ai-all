---
title: "Prototype multi-reviewer result comparison"
label: wayfinder:prototype
parent: nexa-postgres-settings-map
status: open
assignee: qoder
blocked_by:
  - choose-review-task-and-aggregation-model
---

## Question

How should the Console show multiple Reviewer Task results, conflicts, strong-model decisions, source lineage, and Final Findings without overwhelming humans? Create a low-fidelity comparison view for accepted, merged, rewritten, rejected, duplicate, and needs-human-review cases.

## Prototype

Open [Multi-reviewer comparison prototype](../assets/multi-reviewer-comparison.html) and switch variants with `?variant=A`, `?variant=B`, or `?variant=C`, the bottom arrows, or keyboard ← / →.

- **A — Conflict inbox:** disagreement-first layout with side-by-side sources and strong-model decision.
- **B — Evidence matrix:** dense comparison of every source, decision, and human action.
- **C — Review lineage:** task-to-synthesis timeline with source inspection.

Screenshots: [A](../assets/multi-reviewer-comparison-A.png) · [B](../assets/multi-reviewer-comparison-B.png) · [C](../assets/multi-reviewer-comparison-C.png).

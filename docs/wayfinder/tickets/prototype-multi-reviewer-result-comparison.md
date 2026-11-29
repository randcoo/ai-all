---
title: "Prototype multi-reviewer result comparison"
label: wayfinder:prototype
parent: nexa-postgres-settings-map
status: closed
assignee: null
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

## Resolution

The selected design is a hybrid of variants B and C:

- Keep the existing PR Reviews page as the primary queue, Job detail, Final Findings, approval, and publication experience.
- Add Reviewer comparison as an optional tab/section only when multiple Review Tasks or Synthesis exist.
- Use the Evidence Matrix as the comparison layout.
- Replace Worker status cards with a compact horizontal Review Lineage using task-specific icons and short labels.
- Keep conflict/source details accessible from matrix rows rather than replacing the main page.
- Preserve current language tabs, Worker status elsewhere, single-finding actions, and publication flow.

Updated prototype: [Multi-reviewer comparison prototype](../assets/multi-reviewer-comparison.html).

Selected view: [B — Evidence Matrix with horizontal lineage](../assets/multi-reviewer-comparison-B.png).

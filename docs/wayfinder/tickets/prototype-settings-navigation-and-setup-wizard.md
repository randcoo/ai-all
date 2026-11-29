---
title: "Prototype Settings navigation and first-run wizard"
label: wayfinder:prototype
parent: nexa-postgres-settings-map
status: open
assignee: qoder
blocked_by:
  - choose-settings-resource-model
---

## Question

How should the Agent Runner secondary Settings menu and blank-system Setup Wizard look and behave? Create a low-fidelity navigation map and screen flow for Overview, GitHub Connections, Providers & Models, Prompt Templates, Skill Bundles, Workers, Workspaces & Repositories, Feature Flags, and Audit Log.

## Prototype

Open [Settings navigation and setup prototype](../assets/settings-navigation-prototype.html) and switch variants with `?variant=A`, `?variant=B`, or `?variant=C`, the bottom arrows, or keyboard ← / →.

- **A — Sidebar settings:** traditional secondary navigation with all Settings sections.
- **B — Command center:** setup progress, horizontal tabs, configuration cards, and detail workspace.
- **C — Setup wizard:** six-step blank-system flow with in-memory progress and Feature Flag enablement.

Screenshots: [A](../assets/settings-navigation-A.png) · [B](../assets/settings-navigation-B.png) · [C](../assets/settings-navigation-C.png).

## Revised global workspace

The first three variants were rejected because they felt like nested Settings and left too much unused detail space. The revised direction is a single global Settings workspace with module tabs and dense configuration blocks.

Open [Global Settings workspace v2](../assets/settings-workspace-v2.html). Screenshot: [Global Settings workspace v2](../assets/settings-workspace-v2.png).

Every configuration block now includes the relevant management actions: create/add, edit, enable/disable, delete, plus capability operations such as connect, pause, drain, publish, install, filter, and export. Workspaces & Repositories follows organization → repository → access selection.

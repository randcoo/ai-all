---
title: "Prototype Prompt Template and Skill Bundle manifests"
label: wayfinder:prototype
parent: nexa-postgres-settings-map
status: open
assignee: qoder
blocked_by:
  - research-codex-cli-capabilities
---

## Question

What concrete YAML or JSON manifests should Prompt Templates and Skill Bundles use? Create a small provider-neutral example covering variables, versioning, tool/MCP allowlists, Provider adaptations, compatibility rules, validation errors, and Review Job snapshots for human reaction.

## Prototype

- Artifact: [Prompt Template and Skill Bundle Manifest Prototype](../assets/prototype-prompt-and-skill-manifests.html)
- Run: open the HTML directly, or use the local `/prototype-prompt-and-skill-manifests.html` preview.
- The prototype is in-memory only and exposes its pure logic as `window.NexaManifestPrototype`.
- Guided scenarios cover publication/snapshot, undeclared variables, unsafe Bash policy, Codex adaptation, untrusted repository MCP, and published-version immutability.
- Reaction focus: manifest field names, allowlist trust boundaries, Provider adaptation shape, validation error vocabulary, and Review Job snapshot contents.
- Status: awaiting human reaction; this ticket remains open.

---
title: "Prototype Prompt Template and Skill Bundle manifests"
label: wayfinder:prototype
parent: nexa-postgres-settings-map
status: closed
assignee: null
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
- Status: accepted by the user; the artifact remains available as a primary-source prototype.

## Resolution

The Prompt Template and Skill Bundle manifest contract is resolved as follows:

- JSON is the canonical v1 format; YAML authoring/import/export is deferred.
- Prompt manifests declare typed variables and instruction content; undeclared placeholders, missing required values, and type mismatches block snapshots.
- Skill manifests declare skills, read-only tool allowlists, Workspace-approved MCP references, Provider adaptations, and compatibility metadata.
- MVP tool policy allows only `Read`, `Grep`, and `Glob`; repository-trusted MCP and arbitrary tools are rejected.
- Provider adaptations use closed declarative enums, not raw CLI flags; trusted Qoder/Codex adapters own argv and enforcement.
- Draft/published/archived lifecycle, one published version, immutable published content, optimistic concurrency, and canonical JCS SHA-256 checksums are fixed.
- Review Tasks snapshot published manifests, resolved variables, checksums, and the selected Provider adaptation before queueing; retries reuse the snapshot.
- Structured validation errors and warnings use stable codes and JSON pointers.
- Manifest snapshots contain no Secret values, arbitrary commands, executable hooks, or repository-owned MCP configuration.

Full design: [Prompt Template and Skill Bundle Manifest Contract](../assets/prompt-skill-manifest-design.md).

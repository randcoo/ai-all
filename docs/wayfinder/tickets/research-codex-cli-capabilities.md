---
title: "Research Codex CLI capabilities for Nexa"
label: wayfinder:research
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by: []
---

## Question

What current Codex CLI non-interactive flags, authentication options, model selection, structured-output behavior, tool restrictions, configuration directories, skill support, and sandbox constraints are relevant to a read-only PR Review Provider? Capture authoritative source links and compare them with the existing Qoder integration.

## Resolution

Research completed in [Codex CLI capabilities for a read-only PR Review Provider](../assets/codex-cli-research.md).

Key facts:

- `codex exec` supports stdin, JSONL events, output schemas, final-message files, explicit models, and ephemeral sessions.
- Codex has no public Qoder-style `Read,Grep,Glob` tool allowlist.
- `--sandbox read-only` prevents writes but still permits full-disk reads; repository-root confinement requires a custom permission profile or external sandbox.
- Automation should use `CODEX_API_KEY` and an isolated absolute `CODEX_HOME`.
- Repository skills, project config, MCP servers, and hooks are untrusted and require explicit trust handling.
- The built-in `codex exec review` command is not a drop-in replacement for Nexa's structured output path.

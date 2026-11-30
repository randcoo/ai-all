# Design: Provider Skill Bundle Materialization

## Context

`ReviewQueueService.create_job` snapshots Skill manifest/checksum/source reference and selected Provider adaptation. `ProviderExecutionService` creates a fresh Temporary Provider Home but installs only the output schema and Credential environment. Qoder discovers user Skills under its config root's `skills/` directory; Codex discovers `$CODEX_HOME/skills/**/SKILL.md`. Both require YAML frontmatter with a name and description.

## Goals / Non-Goals

**Goals**

- Make the exact published Skill version reproducible on any fixed Reviewer Pod.
- Use native Provider Skill discovery without enabling write/command/network capabilities.
- Keep source verification, snapshot integrity, temporary cleanup, and audit redaction enforceable.

**Non-Goals**

- Copying auxiliary scripts, references, MCP servers, hooks, or arbitrary commands.
- Shared PVCs or Reviewer access to the API-local bundle source root.
- Retroactively reconstructing old Task snapshots from mutable sources.
- Claiming real Provider acceptance without Credentials/profile access.

## Decisions

### 1. Snapshot bounded declared contents

At Job creation, re-run the existing source-tree checksum verification for the exact published version. Capture only manifest-declared entries as UTF-8 text with per-entry SHA-256. Each entry is at most 64 KiB and the total is at most 1 MiB. The snapshot retains version ID, key/version, manifest checksum, source reference, selected adaptation, and entry name/path/invocation/content/checksum.

This avoids a cross-Pod filesystem dependency and makes later source mutation irrelevant. Job creation fails atomically if the source is missing, changed, unsafe, non-text, or oversized.

### 2. Materialize native Skills in Temporary Provider Home

Before Provider invocation, validate the snapshot again and write `skills/{skill-name}/SKILL.md` beneath the fresh 0700 Provider Home. Qoder uses the same directory because `HOME` and `QODER_CONFIG_DIR` point to that Home; Codex uses it through `CODEX_HOME`. Files are 0600 and directories are 0700.

Nexa generates minimal deterministic frontmatter. Qoder automatic Skills are enabled and explicit Skills set `disable-model-invocation: true`. Codex automatic Skills use the same native layout; because the installed Codex prompt discovery still lists explicit entries, explicit Codex Skills are withheld from auto-discovery until a separate explicit-invocation channel exists. The original entry bytes become the Markdown body. No source tree, scripts, symlinks, hooks, or MCP configuration is copied.

### 3. Fail closed on incomplete or tampered snapshots

Old Tasks with Skill metadata but no `skill_entries` return `execution.skill_snapshot_incomplete`. Invalid manifests/adaptations, path traversal, duplicate names, size violations, UTF-8/NUL content, or checksum mismatches return `execution.skill_snapshot_invalid` before the Provider starts. There is no live-source fallback.

### 4. Preserve execution and audit boundaries

Materialization occurs inside the existing Temporary Provider Home context, so success/failure/timeout cleanup is unchanged. The Provider prompt lists installed automatic Skill names. Audit records only Skill key/version/checksum and entry count, never content, prompts, paths, or Secrets.

## Verification

- Unit tests for native layout, generated frontmatter, invocation mode, bounds, traversal, duplicate names, UTF-8/NUL, and content checksum failures.
- PostgreSQL tests proving Job snapshot immutability after source mutation, atomic Job rejection on source drift, installation during Provider execution, and Temporary Home cleanup.
- Existing Provider output/heartbeat/retry tests remain green.
- OpenSpec strict, backend/PostgreSQL regression, documentation link/fence/Secret checks.

## References

- Qoder CLI Skills: https://docs.qoder.com/cli/Skills
- Codex Skills documentation source: https://github.com/openai/codex/blob/7c6a47958abe86590f131848a7af5fd2d4c69819/docs/skills.md

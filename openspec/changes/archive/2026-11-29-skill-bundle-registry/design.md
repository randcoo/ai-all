# Design

## Context

See [proposal.md](proposal.md) and [the Skill Bundles capability spec](specs/agent-runner/skill-bundles/spec.md). The PostgreSQL baseline already provides Bundle/version tables and publication constraints. This change adds safe local-source verification and behavior; Git-source installation is a separate future change.

## Goals / Non-Goals

**Goals:**

- Closed v1 Manifest and Provider adaptation validation.
- Confined, symlink-free local source verification with deterministic tree checksums.
- Immutable versions, ETags, audit, and published-only Task snapshots.

**Non-Goals:**

- Git URL installation, remote downloads, script execution, arbitrary MCP definitions, Provider execution, or frontend UI.
- Secret values or raw CLI flags in manifests/snapshots.

## Decisions

### 1. Source root confinement

Resolve `NEXA_SKILL_BUNDLE_ROOT` and the requested source with `Path.resolve()`. Require the source to be a directory beneath the root. Reject every symlink and non-regular file. Declared entries must resolve inside the source and exist as regular files.

Alternative considered: allowing symlinks within the root. It complicates escape and race guarantees without MVP benefit.

### 2. Deterministic tree checksum

Walk the source in sorted relative-path order without following links. Hash each relative POSIX path, a separator, and file bytes. Store the resulting `sha256:` value as `source_ref`.

### 3. Closed Manifest validation

Validate exact fields and enums for skills, tools, MCP, Qoder/Codex adaptations, and compatibility. Unknown fields, raw flags, commands, URLs, hooks, and non-Workspace MCP trust fail closed.

### 4. Atomic version lifecycle

Draft creation re-verifies source and manifest. Publication archives the old published version while synchronizing manifest status, then publishes the new version. The existing `0002_prompt_lifecycle` trigger semantics also apply to Skill Bundle versions because both use the shared function.

### 5. Snapshot projection

Snapshots include published manifest, manifest checksum, source checksum, source URI, and selected Provider adaptation. They contain no credentials or executable commands. Actual Task materialization remains a later execution concern.

## Risks / Trade-offs

- **Local source changes after verification** → Tree checksum and re-verification on every draft; publication stores the verified checksum.
- **Path race/symlink swap** → Reject symlinks and resolve paths; future hardening can add directory file descriptors.
- **Untrusted MCP/provider config** → Closed enums and Workspace-only references.
- **Git sources unsupported** → Explicit 400/422 response and separate change.

## Migration Plan

No new business-table migration is required. Corrective Alembic revision `0003_version_immutability` generalizes the shared trigger for Prompt and Skill Bundle version tables. Deploy with `DATABASE_URL` and `NEXA_SKILL_BUNDLE_ROOT`.

## Open Questions

None.

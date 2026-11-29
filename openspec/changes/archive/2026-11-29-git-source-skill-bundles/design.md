# Design: Git-source Skill Bundles

## Context

Skill Bundles use closed v1 manifests, confined local source verification, deterministic tree checksums, immutable publication, and published-only Task snapshots. The database already supports `git`; only installation is missing.

## Goals / Non-Goals

**Goals**

- Immutable, reproducible remote source installation.
- No repository-controlled command execution or arbitrary filesystem access.
- Atomic activation and cleanup on every failure path.

**Non-Goals**

- Private repository Secret injection, branch/tag resolution, submodules, Git LFS, hooks, or automatic updates.
- YAML manifests or new Provider commands.

## Decisions

### 1. Explicit source contract

Create/version-write requests add `source_type: "local" | "git"` defaulting to `local`, plus optional `source_ref`. Git requires a full lowercase commit SHA; local ignores `source_ref`. Existing callers remain valid.

### 2. Closed Git URI policy

Accepted forms are `https://host/path` and `ssh://host/path`. URIs must not contain userinfo, query, fragment, percent-encoding, control characters, or option-like prefixes. HTTP, file, ext, and local paths are rejected before process execution. Destinations must resolve to public addresses unless the operator explicitly lists the host in `NEXA_SKILL_GIT_ALLOWED_HOSTS`; HTTP redirects are disabled.

### 3. Bounded fixed-argv installer

The service invokes `git` without a shell, with a 60-second timeout, `GIT_TERMINAL_PROMPT=0`, `GIT_CONFIG_NOSYSTEM=1`, disabled hooks/credential helpers/SSH agent, non-interactive SSH, and file/ext protocols disabled. Git runs in a new process group; timeout kills and waits for the whole group. It clones without checkout, checks out the requested SHA detached, and verifies `rev-parse HEAD` exactly.

### 4. Atomic source activation

Clone and verification occur in a unique temporary directory under the configured root. Manifest validation happens before clone. The checked-out tree is verified inside the temporary directory, `.git` metadata is excluded from hashing and rejected as a skill entry, and only then is the tree atomically renamed. Temporary trees and newly activated trees are removed on every failed exit before database commit.

### 5. Opaque persisted source reference

`skill_bundle_versions.source_ref` stores `git:<commit>:<tree-checksum>` for Git sources and remains the existing `sha256:` tree checksum for local sources. Migration `0006_skill_version_source` adds immutable `source_type` and `source_uri` columns to each version, backfilling from the bundle with the immutability trigger temporarily disabled inside the migration transaction. Publish and Task snapshots use version-level source identity, never the mutable latest bundle source.

## Verification

- Unit tests cover URI/ref validation, fixed argv/environment, timeout/failure cleanup, exact Head mismatch, and atomic rename.
- PostgreSQL tests cover create/version-write/publish/snapshot with a fake installer and real database constraints.
- API tests cover default local compatibility, Git request forwarding, and problem details.
- Real remote acceptance requires a reachable credential-free HTTPS/SSH repository and is not represented by mocks.

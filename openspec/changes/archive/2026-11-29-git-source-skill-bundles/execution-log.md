# Execution Log

## 2026-11-30 — Git-source Skill Bundle design

- Confirmed the database enum already supports `git`; service/router currently hard-code `local`.
- Created proposal/design/spec/tasks for credential-free HTTPS/SSH sources, immutable commit refs, bounded fixed-argv installation, atomic activation, and failure cleanup.
- Preserved existing local source defaults and published-only Task snapshot semantics.
- Deferred private repository credentials, submodules/LFS, hooks, branch/tag resolution, and automatic updates.

## 2026-11-30 — Git-source implementation and hardening

- Added closed HTTPS/SSH URI and immutable commit validation, public-address/operator-allowlist destination checks, disabled redirects, ambient SSH agent/proxy/credential isolation, fixed argv, and process-group timeout cleanup.
- Added pre-clone manifest validation, verification inside the temporary tree, `.git` metadata exclusion/rejection, atomic activation, and cleanup on every pre-commit failure path.
- Added `0006_skill_version_source` with immutable per-version source type/path, trigger-safe backfill, version-level publish verification, and version-level Task snapshots.
- Hardened manifest collection validation so malformed unhashable tool/capability entries return `skill_bundle.tool_policy` instead of leaking `TypeError`.
- Git source unit/API tests: `31 passed`; full backend regression: `240 passed, 96 skipped, 1 warning`; complete PostgreSQL suite: `96 passed`.
- Strict OpenSpec validation passed; regression tests cover encoded userinfo, empty query/fragment, private destinations, validator-before-activation, timeout cleanup, Git draft update/publish, old-version source identity, and invalid-manifest cleanup.
- Schema verifier reported revision `0006_skill_version_source`, 48 tables, 23 ENUMs, 113 indexes, and `valid: true` after applying the migration to local `ai_factory`.
- Real GitHub acceptance: cloned `https://github.com/randcoo/ai-all.git` at `7e05c3e3ba0201473963867c691a63e0622b57ca`, created the remote fixture Bundle (`200`), published it (`200`), and generated a Codex snapshot (`200`) whose source_ref contains the exact commit and tree checksum.
- Documentation link/fence/Secret check: 157 tracked/new Markdown files passed after archive.
- Archived as `2026-11-29-git-source-skill-bundles`; all 16 canonical specs passed strict validation.
- Implementation committed as `7e05c3e` and pushed to `origin/main`; delivery task closed in the follow-up commit.

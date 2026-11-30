# Execution Log

## 2026-11-30 — Skill materialization design

- Confirmed there are no active OpenSpec changes after Kubernetes workload delivery.
- Reviewed Provider Execution, Skill Bundle, Git-source Skill Bundle, and Review Task Queue canonical specs.
- Confirmed Task snapshots currently omit Skill entry contents and Provider Home installs no Skills.
- Verified Qoder user Skill layout and Codex `$CODEX_HOME/skills` layout from authoritative documentation.
- Selected bounded declared-entry snapshot capture to avoid shared PVC/API-local source dependencies on fixed Reviewer Pods.

## 2026-11-30 — Skill materialization implementation

- Added `skill_execution.py`: secure dirfd/openat no-follow source traversal, streaming canonical tree hash and same-descriptor declared-entry capture, bounded UTF-8 contents with per-entry SHA-256, fail-closed snapshot validation, and native `skills/{name}/SKILL.md` materialization with deterministic frontmatter.
- Review Job creation now atomically captures Skill contents; source drift aborts Job creation, and later source mutation/removal does not affect existing Tasks.
- Bundle snapshot API now returns the same materializable `skill_entries` plus source URI for operator inspection; Review Task snapshots omit the API-local path.
- Provider Execution installs automatic/explicit Skills in the Temporary Home before adapter invocation, lists automatic names in the Prompt, and records only the Task-column Skill version ID and validated entry count in Audit.
- Old/incomplete/tampered snapshots fail before Provider startup with stable error codes; Temporary Home cleanup remains enforced.
- Unit coverage includes native layout, invocation mode, checksum tampering, traversal, duplicates, UTF-8/NUL, 64 KiB per-entry and 1 MiB total limits. PostgreSQL coverage includes immutable capture, atomic drift rejection, real execution installation, source removal, cleanup, and redacted Audit.
- Real Qoder CLI discovery was verified with `qodercli --config-dir <temporary-home> skills list`: it discovered `correctness-review [on]` at the materialized native path. Real Codex discovery was verified with `CODEX_HOME=<temporary-home> codex debug prompt-input`: the model-visible input contained automatic `correctness-review`. Explicit Codex entries use `agents/openai.yaml` policy and were absent from implicit prompt discovery. These are discovery checks only, not real model Reviews.
- Full regression: backend `267 passed, 105 skipped`; real PostgreSQL `105 passed`; frontend `36 passed` and production build passed; OpenSpec strict valid; 13 Markdown files passed link/fence/Secret-pattern checks.

## 2026-11-30 — Independent review remediation

- Replaced verify/read/re-verify capture with secure dirfd/openat traversal, no-follow directory/file opens, regular-file checks, canonical streaming hash, and entry capture from the same descriptors. Added deterministic concurrent-replacement and intermediate-symlink tests.
- Source verification now streams file bytes in bounded chunks instead of `read_bytes()`.
- Codex explicit Skills are installed with `agents/openai.yaml` `policy.allow_implicit_invocation: false`; real `codex debug prompt-input` confirmed they are hidden from implicit invocation while remaining on disk.
- Malformed entry names return `execution.skill_snapshot_invalid`; Audit uses only Task-column Skill version ID and list-validated entry count so malformed snapshots cannot mask errors or inject metadata.
- Remediation regression: backend `271 passed, 106 skipped`; real PostgreSQL `106 passed`.

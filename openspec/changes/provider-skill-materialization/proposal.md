# Proposal: Provider Skill Bundle Materialization

## Why

Review Tasks already snapshot published Skill Bundle metadata, but Provider Execution currently ignores it. Reviewers therefore cannot apply the selected published skill, and Kubernetes Reviewer Pods cannot rely on an API-local Skill source directory.

## What Changes

- Capture the declared Skill entry contents into the immutable Review Task snapshot after re-verifying the published version's source tree.
- Validate and materialize only those declared entries into each Temporary Provider Home using Qoder/Codex-native `skills/{name}/SKILL.md` layout.
- Generate deterministic frontmatter, enforce size/text/path limits, preserve automatic/explicit invocation intent, and copy no scripts or arbitrary source files.
- Fail closed when an old/incomplete/tampered Skill snapshot cannot be materialized.
- Add unit and PostgreSQL integration coverage for immutable capture, source mutation, Provider Home installation, cleanup, and redacted audit.

## Capabilities

### Modified Capabilities

- `agent-runner/review-task-queue`: Task snapshots include bounded, checksummed declared Skill contents.
- `agent-runner/skill-bundles`: published-only execution snapshots carry materializable entries.
- `agent-runner/provider-execution`: Temporary Provider Home installs validated native Skills before invocation.

## Impact

- Review Queue snapshot construction and Provider Execution.
- Skill Bundle tests and PostgreSQL Task/Provider integration tests.
- Backend API/configuration/security documentation.
- No PostgreSQL schema migration: the change extends existing JSON snapshot data.
- Existing Tasks with Skill metadata but no captured entries fail explicitly; execution never falls back to a mutable live source.
- Real Provider invocation remains a separate acceptance gate requiring active Credentials and a trusted Codex profile.

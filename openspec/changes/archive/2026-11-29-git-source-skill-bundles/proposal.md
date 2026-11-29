# Change: Git-source Skill Bundles

## Why

The Skill Bundle schema and Registry already support `git`, but creation and draft updates hard-code confined local directories. Operators need a safe way to install reviewed Skill Bundles from a remote Git repository without trusting repository hooks, arbitrary protocols, mutable refs, or Secret-bearing URLs.

## What Changes

- Extend Skill Bundle create/version-write contracts with `source_type` and an immutable 40-character Git `source_ref`.
- Allow only credential-free HTTPS and SSH Git URIs; reject local/file/ext protocols, URL userinfo, query/fragment, and option-like refs.
- Clone with hooks and credential helpers disabled, no interactive prompts, bounded timeout, detached checkout, and exact Head verification.
- Verify the checked-out tree with the existing symlink/path/entry checks and deterministic source-tree checksum before atomic activation inside `NEXA_SKILL_BUNDLE_ROOT`.
- Persist an opaque source reference containing commit and tree checksum plus immutable per-version source type/path; failed clone/verification/database writes leave no active partial bundle.
- Add unit/API/PostgreSQL tests and document external-network acceptance limits.

## Capabilities

### New Capabilities

- `agent-runner/git-source-skill-bundles`: confined remote Git installation for immutable Skill Bundle versions.

### Modified Capabilities

- `agent-runner/skill-bundles`: create and draft-version source contracts accept Git in addition to local directories.

## Impact

- Extends the existing Skill Bundle service/router/tests and adds roll-forward migration `0006_skill_version_source` for immutable version-level source identity.
- Does not execute repository hooks, scripts, Provider commands, or MCP configuration.
- Does not add private-repository token injection; credentials remain outside source URIs.

Primary reference: [Prompt and Skill manifest design](../../../../docs/wayfinder/assets/prompt-skill-manifest-design.md).

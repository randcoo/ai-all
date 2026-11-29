# Proposal

## Why

The distributed Review Task Queue now creates immutable execution snapshots but does not invoke Qoder/Codex or persist raw Task Findings. This change completes that execution seam with exact credential resolution, isolated Provider Homes, fixed CLI adapters, structured output validation, heartbeats, and atomic Finding persistence.

## What Changes

- Add a Provider Execution module that executes only a running Task owned by the requesting Worker.
- Resolve the exact snapshotted Provider Credential version, re-check revocation/expiry, and create a fresh `0700` Temporary Provider Home.
- Render the snapshotted Prompt manifest with resolved variables and the fixed structured Review schema.
- Add Qoder and Codex adapters with fixed argv, minimal environment, process-group timeout, read-only policy, and sanitized errors.
- Require a trusted Codex permission profile for repository-only reads; fail closed when it is unavailable.
- Maintain Task Lease heartbeats during Provider execution.
- Validate structured output and atomically persist raw Task Findings plus Task completion.
- Classify timeout/transport failures as transient and invalid output/auth/configuration failures as permanent.
- Add an authenticated Worker execution route and redacted Audit Events.
- Do not add automatic publication, Synthesis, frontend UI, browser login, or K8s deployment in this change.

## Capabilities

### New Capabilities

- `agent-runner/provider-execution`: Qoder/Codex Task execution, exact credential resolution, isolated Provider Homes, structured raw Findings, heartbeats, and failure classification.

### Modified Capabilities

None.

## Impact

- New backend Provider Execution module, adapters, routes, and tests.
- Extends `StructuredReview` with issue taxonomy and extends the queue with atomic Finding completion.
- Reuses Provider Credential, Prompt/Skill snapshots, Temporary Provider Home, and Review Task Lease/Attempt tables.
- Requires `DATABASE_URL`, a deployment KEK, Provider CLI binaries, and a trusted Codex permission profile for Codex execution.
- No schema migration, real GitHub publication, or external credential exposure is included.
- Primary references: [Codex CLI research](../../../../docs/wayfinder/assets/codex-cli-research.md), [Provider Credential design](../../../../docs/wayfinder/assets/provider-credential-design.md), and [Manifest contract](../../../../docs/wayfinder/assets/prompt-skill-manifest-design.md).

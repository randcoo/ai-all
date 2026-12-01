# Change: Findings-Driven Remediation

## Why

Nexa Review Jobs produce Final Findings, but a human must still copy each suggestion into a branch by hand. For pull requests Nexa itself opened, that copy-and-retry loop is repetitive and error-prone: the same classes of defect recur across rounds, and nothing guarantees the fix is verified by CI before it lands.

Automation-created pull requests already carry machine-readable lineage (the Review Job and its Final Findings). They are therefore the safe subset where Nexa may propose concrete code changes automatically.

## What Changes

- Add an `agent_runner.remediation_runs` state machine that turns actionable Final Findings into a fix branch, commit, and marked Pull Request.
- Cap remediation at two rounds; a second review that still finds issues blocks the run instead of looping.
- Require an explicit list of GitHub check names; merge only succeeds when every named check reports `success` for the exact remediation Head.
- Recognize remediation PRs from the `nexa/remediation/**` branch and `<!-- nexa:remediation -->` marker produced by the publication adapter, so a human-authored PR can never opt into automation.
- Expose canonical remediation routes and a Console panel with Live and Demo adapters.

## Capabilities

### New Capabilities

- `agent-runner/findings-remediation`: Findings-driven automated fix PRs for automation-created pull requests.
- `frontend/remediation-console`: Console entry point for starting and observing remediation runs.

### Modified Capabilities

- `agent-runner/review-task-queue`: Review Jobs now persist `automation_created` and derive it from the remediation PR marker.

## Impact

- New PostgreSQL table, Alembic revision `0008_findings_remediation`, and verification baseline update.
- GitHub publication adapter gains branch/commit/PR/check/merge operations scoped to `nexa/remediation/**`.
- Frontend Agent Runner Live and Demo clients gain three remediation operations.
- Human approval of individual Findings is unchanged; publication of Findings remains a separate, human-initiated action.

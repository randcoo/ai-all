# Design: PostgreSQL Feature Gates

## Context

The Registry defaults the Global Setting `platform.feature.agent_runner.enabled` and Feature Flags `agent_runner.review.enabled`/`agent_runner.synthesis.enabled` to false. `SettingsService.resolve_setting`/`resolve_flag` already implement Global/Workspace/default precedence. No Agent Runner PostgreSQL service currently calls them.

## Goals / Non-Goals

**Goals**

- Make Settings authoritative for API and Worker execution.
- Stop new Jobs, Claims, Provider calls, and strong-model Synthesis while disabled.
- Preserve read access, human Final Finding review, and Publisher recovery.
- Fail closed on unavailable or incompatible Settings state.

**Non-Goals**

- Dynamic Kubernetes scaling or Settings-driven replica management.
- Gating legacy SQLite Demo/Poller behavior in this change.
- Automatically publishing GitHub content or bypassing human approval.

## Decisions

### 1. Shared Feature Gate module

Add `feature_gates.py` with a small service over `SettingsService`. It resolves the Global master Setting and Workspace Feature Flags, exposes `require_module`, `require_review`, `require_synthesis`, `review_snapshot`, and `claimable_workspace_ids`. Errors carry stable codes: `feature_flag.module_disabled`, `feature_flag.review_disabled`, `feature_flag.synthesis_disabled`, and `feature_gates.unavailable`.

### 2. Job creation and immutable snapshot

`create_job` requires master + Review before opening its write transaction. The Job `config_snapshot` records effective master/Review/Synthesis values, sources, and schema versions. Denied creation persists no Job/Task.

### 3. Gate-aware Claim

Claim resolves current effective Review state, not the historical Job snapshot. If the master is false, Claim returns no Task. Otherwise it computes Workspace IDs whose effective Review flag is true and filters queued Tasks to those Workspaces. A Workspace false override wins over Global true; Workspace true may enable Review only while the Global master is true. Workers continue idle heartbeats when no Task is claimable.

### 4. Provider and Synthesis re-check

Immediately before Provider startup, execution re-checks master + Review for the Task Workspace. Disabled execution fails the Task permanently with a sanitized gate code and starts no CLI. Strong-model Synthesis re-checks master + Synthesis before building/invoking. Manual Final Finding fallback requires only the module master because it is a human authoring path, not a Provider execution path.

### 5. Availability and read boundary

Settings storage/validation failures become 503 and never fall back to defaults, environment, or SQLite. Read/list/status routes remain available when flags are false so existing Jobs, Findings, and Audit can be inspected. Publisher recovery remains enabled to clean stale Attempts without publishing unapproved content.

## Verification

- PostgreSQL tests for default-deny, Global/Workspace precedence, denied Job creation, gate-aware Claim, disabled Provider startup, Synthesis denial, Settings outage, and read availability.
- Existing execution tests run with explicit enabled flag fixtures.
- Backend/PostgreSQL/frontend regression, OpenSpec strict, documentation link/fence/Secret checks.

# Proposal: PostgreSQL Feature Gates

## Why

Settings already defines the Agent Runner master Setting and Review/Synthesis Feature Flags, but PostgreSQL Job creation, Task Claim, Provider Execution, and Synthesis do not enforce them. A disabled module can therefore still accept and execute work even though the Console hides or disables controls.

## What Changes

- Add one fail-closed Feature Gate module backed by the existing Settings Registry and PostgreSQL Runtime role.
- Enforce the Global Agent Runner master Setting and effective Workspace Review Feature Flag at Job creation, Task Claim, and immediately before Provider invocation.
- Enforce the Global Agent Runner master Setting and effective Workspace Synthesis Feature Flag before strong-model Synthesis; manual Final Finding fallback remains a human path when the module itself is enabled.
- Keep read/list/status APIs available while execution is disabled.
- Snapshot effective gate state in immutable Review Job configuration for auditability.
- Return stable RFC 9457 errors and fail closed on Settings storage errors.
- Enable flags explicitly in PostgreSQL test fixtures while preserving default-false production behavior.

## Capabilities

### Modified Capabilities

- `agent-runner/review-task-queue`: execution gates and gate-aware Claim.
- `agent-runner/provider-execution`: pre-invocation gate re-check.
- `agent-runner/review-synthesis`: pre-Synthesis gate enforcement.
- `platform/settings-registry`: authoritative API/Worker enforcement boundary.

## Impact

- Settings, Review Queue, Provider Execution, and Synthesis services/tests.
- Backend API/configuration/security documentation.
- No schema migration: Feature Flag rows and JSON Job configuration already exist.
- Publisher stale recovery and read-only APIs remain available for operational cleanup.
- Real Provider/GHES acceptance remains a separate external gate.

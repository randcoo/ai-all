# Tasks

## 1. Gate contract

- [x] 1.1 Add failing tests for default-deny, Global/Workspace precedence, immutable gate snapshot, and Settings outage.
- [x] 1.2 Implement the shared fail-closed Feature Gate module and Job creation enforcement.

## 2. Worker and Synthesis enforcement

- [x] 2.1 Add failing PostgreSQL tests proving disabled Workspaces are not claimed and disabled Provider execution starts no CLI.
- [x] 2.2 Implement gate-aware Claim and pre-invocation Provider re-check.
- [x] 2.3 Add failing Synthesis tests for disabled flag/module and manual fallback boundary.
- [x] 2.4 Implement Synthesis enforcement while preserving read/manual/Publisher recovery behavior.

## 3. Verification and delivery

- [x] 3.1 Enable flags explicitly in PostgreSQL test fixtures and add API error-contract coverage.
- [x] 3.2 Update backend API/configuration/security documentation and test inventory.
- [x] 3.3 Run backend/PostgreSQL/frontend regression, OpenSpec strict, documentation checks, archive, commit, and push `origin/main`.

## Follow-up

- Evaluate supplemental CLI polling and publication controls under the same master gate in a separate change.

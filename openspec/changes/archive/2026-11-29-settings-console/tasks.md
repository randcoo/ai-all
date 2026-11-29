# Tasks

## 1. Contracts and current UI verification

- [x] 1.1 Verify the approved Settings v3 assets, existing Console shell/navigation, shared API client, frontend test setup, and Settings Registry response/error shapes.
- [x] 1.2 Define Settings Console routes, module groups, Workspace/scope state, definition-driven editor types, and Feature Flag navigation contract.

## 2. API and state

- [x] 2.1 Extend the shared API client for definitions, effective Settings, Global/Workspace mutations/deletes, Feature Flags, and snapshots.
- [x] 2.2 Implement Settings state with loading/error/empty states, ETags, dirty drafts, conflict recovery, and no local persistence fallback.
- [x] 2.3 Implement effective Feature Flag loading and navigation visibility with core Review always reachable.

## 3. Console interface

- [x] 3.1 Add global Settings navigation, approved v3 secondary module rail, Workspace selector, and full-width Settings list-card stack.
- [x] 3.2 Implement definition-driven typed Setting editors with source/override/schema indicators and Global/Workspace create/update/delete.
- [x] 3.3 Implement Secret-safe rejection and dedicated integration links.
- [x] 3.4 Implement Feature Flag enable/disable with required reason and confirmation.
- [x] 3.5 Implement RFC 9457 field/status errors, 428/409 conflict panel, retry/unavailable states, and snapshot preview.
- [x] 3.6 Apply responsive, keyboard, focus, label, and status-announcement accessibility requirements.

## 4. Verification and delivery

- [x] 4.1 Add Vitest/Testing Library tests for editors, scopes, errors, conflicts, flags, snapshots, and navigation.
- [x] 4.2 Add Playwright coverage for the Settings golden path and narrow viewport; verify against live backend.
- [x] 4.3 Run frontend tests, TypeScript build, backend regression, OpenSpec strict, link/fence/secret checks, and record evidence.
- [ ] 4.4 Archive, commit, and push `origin/main`.

## Workflow follow-up

- Enforce master Review/Synthesis Feature Flags in PostgreSQL Review APIs and Workers, not only in the Console.
- Continue Git-source Skill Bundle installation, audit retention, and Kubernetes deployment/Worker validation.

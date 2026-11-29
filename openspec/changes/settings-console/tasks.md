# Tasks

## 1. Contracts and current UI verification

- [ ] 1.1 Verify the approved Settings v3 assets, existing Console shell/navigation, shared API client, frontend test setup, and Settings Registry response/error shapes.
- [ ] 1.2 Define Settings Console routes, module groups, Workspace/scope state, definition-driven editor types, and Feature Flag navigation contract.

## 2. API and state

- [ ] 2.1 Extend the shared API client for definitions, effective Settings, Global/Workspace mutations/deletes, Feature Flags, and snapshots.
- [ ] 2.2 Implement Settings state with loading/error/empty states, ETags, dirty drafts, conflict recovery, and no local persistence fallback.
- [ ] 2.3 Implement effective Feature Flag loading and navigation visibility with core Review always reachable.

## 3. Console interface

- [ ] 3.1 Add global Settings navigation, grouped module rail, Workspace selector, summary header, and dense content/detail layout.
- [ ] 3.2 Implement definition-driven typed Setting editors with source/override/schema indicators and Global/Workspace create/update/delete.
- [ ] 3.3 Implement Secret-safe rejection and dedicated integration links.
- [ ] 3.4 Implement Feature Flag enable/disable with required reason and confirmation.
- [ ] 3.5 Implement RFC 9457 field/status errors, 428/409 conflict panel, retry/unavailable states, and snapshot preview.
- [ ] 3.6 Apply responsive, keyboard, focus, label, and status-announcement accessibility requirements.

## 4. Verification and delivery

- [ ] 4.1 Add Vitest/Testing Library tests for editors, scopes, errors, conflicts, flags, snapshots, and navigation.
- [ ] 4.2 Add Playwright coverage for the Settings golden path and narrow viewport; verify against live backend.
- [ ] 4.3 Run frontend tests, TypeScript build, backend regression, OpenSpec strict, link/fence/secret checks, and record evidence.
- [ ] 4.4 Archive, commit, and push `origin/main`.

## Workflow follow-up

- Continue Git-source Skill Bundle installation, audit retention, and Kubernetes deployment/Worker validation.

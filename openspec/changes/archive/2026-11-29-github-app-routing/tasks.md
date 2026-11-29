# Tasks

## 1. Configuration and adapter contracts

- [x] 1.1 Implement typed errors, Secret-reference validation, and GHES host validation; verify public GitHub and raw Secret rejection.
- [x] 1.2 Implement `GitHubClient` and `SecretResolver` interfaces with unavailable defaults; verify 503 behavior and no raw token persistence.
- [x] 1.3 Implement raw-body HMAC verification; verify valid, missing, malformed, and invalid signatures.

## 2. Persistence and routing

- [x] 2.1 Implement Enterprise Instance and App configuration CRUD; verify one host, Secret references, metadata-only responses, and audit.
- [x] 2.2 Implement Installation records, token adapter calls, Workspace bindings, and atomic primary switching; verify one primary and unavailable client behavior.
- [x] 2.3 Implement Service Account connections and Repository registrations; verify default-off fallback, access-mode consistency, and Workspace scoping.
- [x] 2.4 Implement webhook delivery persistence/deduplication and Workspace routing; verify invalid signature creates no row, duplicate delivery is idempotent, and unbound Installation is ignored.
- [x] 2.5 Implement stale-SHA protection and PR-state updates; verify older/equal events are ignored and newer events update state.
- [x] 2.6 Implement redacted Audit Events; verify configuration/binding/connection/token/webhook actions contain no raw Secret or token.

## 3. HTTP adapter

- [x] 3.1 Add authenticated GitHub configuration/binding/connection/repository routes; verify 400/401/404/409/503 and metadata-only output.
- [x] 3.2 Add unauthenticated signed webhook route with required GitHub headers; verify 401/400/200/ignored/duplicate behavior.
- [x] 3.3 Add PostgreSQL-backed service/API integration tests with fake Secret resolver and GitHub client.

## 4. Documentation and verification

- [x] 4.1 Document GHES App configuration, Secret references, webhook headers, routing, stale-SHA, PAT fallback, and adapter requirements; verify examples contain placeholders only.
- [x] 4.2 Run full backend regression, OpenSpec strict validation, link/fence checks, and secret scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `integrations/github-app-routing` becomes canonical.
- Continue with Review Plan/Task queue and Provider execution.

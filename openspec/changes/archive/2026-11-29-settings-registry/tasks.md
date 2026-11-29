# Tasks

## 1. Registry and validation

- [x] 1.1 Define immutable Setting and Feature Flag Registry entries for the initial catalog; verify import-time duplicate/scope tests and definition listing.
- [x] 1.2 Implement typed validators and recursive Secret-field rejection; verify valid/invalid boolean, integer, enum, duration, object, resource-reference, and Secret cases.
- [x] 1.3 Add typed Settings domain errors and RFC 9457 problem models; verify status/code/detail/field-error mapping.

## 2. Persistence, precedence, and concurrency

- [x] 2.1 Implement PostgreSQL Runtime engine dependency and Workspace existence checks; verify missing `DATABASE_URL` produces 503 and unknown Workspace produces 404.
- [x] 2.2 Implement Global/Workspace/default resolution with source metadata and fail-closed stored-schema validation; verify precedence, delete fallback, and incompatible-value scenarios.
- [x] 2.3 Implement independent Feature Flag resolution and reasoned mutation; verify defaults, Workspace precedence, missing reason, and unknown code.
- [x] 2.4 Implement strong ETags, `SELECT FOR UPDATE`, missing/stale `If-Match`, and concurrent-create conflict mapping; verify 428/409 and no mutation on conflict.
- [x] 2.5 Implement transactional redacted Audit Events for Setting and Flag mutations; verify audit failure rolls back and payloads contain no Secret fields.

## 3. HTTP adapter

- [x] 3.1 Add authenticated `/api/settings/v1/definitions` and `/effective` routes; verify response schemas, source metadata, ETag headers, and 401 behavior.
- [x] 3.2 Add Global and Workspace PATCH/DELETE routes with role enforcement; verify Owner/Admin/Member boundaries and read-only keys.
- [x] 3.3 Add Feature Flag list/update routes; verify global/Workspace body handling, reason requirement, ETag, and problem responses.
- [x] 3.4 Add snapshot route; verify requested keys/flags, immutable result shape, and authorization.

## 4. Documentation and integration

- [x] 4.1 Document Settings configuration, API, precedence, ETag, errors, and audit in backend docs; verify all documented requests against the test client.
- [x] 4.2 Add PostgreSQL-backed service/API integration tests to CI; verify the full backend suite passes with the baseline database.
- [x] 4.3 Run final regression, OpenSpec strict validation, link/fence checks, and schema drift verification; record evidence in `execution-log.md`.

## Workflow follow-up

- Review the completed change and archive it so `platform/settings-registry` becomes a canonical spec.
- Continue with the Settings Console UI as a separate change.

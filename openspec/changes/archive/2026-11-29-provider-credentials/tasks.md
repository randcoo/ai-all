# Tasks

## 1. Cryptographic envelope

- [x] 1.1 Add local KEK loading from file and test-only hex with strict 32-byte validation; verify missing/malformed keys fail closed without logging material.
- [x] 1.2 Implement AES-256-GCM DEK encryption, KEK wrapping, canonical AAD, and decrypt; verify round-trip, tamper, wrong-key, and metadata-mismatch cases.
- [x] 1.3 Add metadata masking and redaction helpers; verify Secret, ciphertext, nonce, DEK, and KEK never appear in output.

## 2. Credential lifecycle persistence

- [x] 2.1 Implement create with injected Provider validation, next-version allocation, one-active enforcement, registry metadata, and audit; verify validation failure creates no row.
- [x] 2.2 Implement atomic rotate; verify new active + old decrypt-only commit together and concurrent activation conflicts.
- [x] 2.3 Implement revoke and expiry checks; verify future resolve fails and no fallback occurs.
- [x] 2.4 Implement exact-version resolve; verify owner/Provider/version/KEK matching, decrypt-only historical use, tamper failure, and `last_used_at`.
- [x] 2.5 Implement list/get metadata; verify responses exclude all cryptographic and Secret fields.

## 3. Isolation and HTTP adapter

- [x] 3.1 Implement Temporary Provider Home context manager; verify `0700`, unique paths, minimal Qoder/Codex environment, and cleanup on success/error.
- [x] 3.2 Add metadata-only credential routes with trusted `BOOTSTRAP_USER_ID`; verify 401/403/404/409/503 and no client-controlled User ID.
- [x] 3.3 Wire default unavailable Provider validator; verify create/rotate return 503 instead of activating unchecked Secrets.
- [x] 3.4 Add redacted Audit Events for create/rotate/revoke/resolve failures; verify payloads contain IDs/status only.

## 4. Documentation and verification

- [x] 4.1 Document KEK configuration, credential API, lifecycle, isolation, backup, and recovery; verify examples contain placeholders only.
- [x] 4.2 Add cryptography and PostgreSQL/API tests to CI; verify the full backend suite passes.
- [x] 4.3 Run final security regression, OpenSpec strict validation, link/fence checks, and secret-pattern scan; record evidence in `execution-log.md`.

## Workflow follow-up

- Archive the change after review so `integrations/provider-credentials` becomes canonical.
- Continue with Model Profiles and real Provider validator adapters.

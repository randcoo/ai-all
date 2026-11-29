# Proposal

## Why

Nexa must let each User use Qoder or Codex without storing Provider Secret plaintext in PostgreSQL, API responses, logs, Review Tasks, or Audit Events. The PostgreSQL baseline already has credential and key-registry tables; the missing behavior is a complete encrypted lifecycle and a safe resolution interface for future Workers.

## What Changes

- Add a local 32-byte KEK provider loaded from a read-only file or test-only environment value.
- Add per-credential random DEKs, AES-256-GCM Secret encryption, KEK-wrapped DEKs, fresh 12-byte nonces, full tags, and AAD binding.
- Add per-User Provider credential versions with one active version and atomic activation.
- Add create, rotate, revoke, list, metadata, exact-version resolve, and expiry checks.
- Add a Provider validation interface; unavailable real validators return 503 instead of activating unchecked Secrets.
- Add fresh `0700` Temporary Provider Homes with guaranteed cleanup and minimal environment projection.
- Add metadata-only `/api/integrations/v1/provider-credentials` routes and redacted Audit Events.
- Add cryptography dependency and security regression tests.
- Do not add Model Profile UI, real Qoder/Codex network validation, Task execution, KMS/HSM, browser login, or plaintext recovery.

## Capabilities

### New Capabilities

- `integrations/provider-credentials`: Per-user encrypted Provider Credential lifecycle, exact-version resolution, isolation, metadata API, and audit.

### Modified Capabilities

None.

## Impact

- New backend Provider Credential module, cryptography dependency, API routes, and tests.
- Reuses `integrations.provider_credentials`, `integrations.credential_key_registry`, `integrations.provider_catalog`, `platform.users`, and `platform.audit_events`.
- Requires `DATABASE_URL`, `BOOTSTRAP_USER_ID`, and a deployment KEK for HTTP use.
- No schema migration, frontend change, SQLite cutover, or real external Provider call is included.
- Primary reference: [Provider Credential Design](../../../../docs/wayfinder/assets/provider-credential-design.md).

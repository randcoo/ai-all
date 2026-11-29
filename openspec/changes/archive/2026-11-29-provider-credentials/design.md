# Design

## Context

See [proposal.md](proposal.md) and [the Provider Credential capability spec](specs/integrations/provider-credentials/spec.md). The PostgreSQL baseline already provides credential and key-registry tables. This change adds cryptographic behavior, lifecycle transactions, metadata API, and isolation without invoking real Qoder/Codex services.

## Goals / Non-Goals

**Goals:**

- Envelope encryption with local KEK, per-version DEK, AES-256-GCM, and canonical AAD.
- Atomic create/rotate/revoke with exact-version resolve and fail-closed status checks.
- Metadata-only API, trusted Bootstrap identity, redacted audit, and temporary Home cleanup.
- A Provider validator seam that refuses unchecked activation when no real adapter is configured.

**Non-Goals:**

- Real Provider network validation, Model Profiles, Review Task execution, or frontend UI.
- Enterprise KMS/HSM, cross-region replication, browser login, or plaintext recovery.
- KEK/DEK batch rotation, automated expiry renewal, or schema migration.

## Decisions

### 1. cryptography AESGCM primitives

Use `cryptography.hazmat.primitives.ciphers.aead.AESGCM`. Generate 32-byte DEKs and 12-byte nonces with `secrets.token_bytes`; require 16-byte tags and 32-byte KEKs. Encrypt UTF-8 Secret bytes and return bytes only inside the module.

Alternative considered: implementing AEAD manually. It increases risk and is unnecessary.

### 2. Canonical AAD

Serialize a fixed metadata object with JSON canonical ordering and UTF-8. Bind credential ID, owner, Provider, AEAD name, format version, DEK ID, KEK reference, KEK version, and KEK material ID. Any metadata mismatch fails authentication.

### 3. Local KEK provider

Production loads a 32-byte KEK from `NEXA_KEK_FILE` with restrictive file permissions. `NEXA_KEK_HEX` is accepted only for local tests. `NEXA_KEK_REF` and `NEXA_KEK_VERSION` identify the registry row. The non-secret material ID is a SHA-256 prefix of the KEK.

Alternative considered: Kubernetes Secret environment value. A read-only file avoids command-line and environment inspection exposure.

### 4. Provider validator seam

`CredentialValidator.validate(provider_code, secret)` is injected. The HTTP default is `UnavailableCredentialValidator`, which returns 503 rather than activating unchecked Secrets. Tests inject a fake validator; real Qoder/Codex adapters arrive with execution changes.

### 5. Atomic lifecycle transactions

Create/rotate locks existing User+Provider rows, validates the Secret before the transaction, allocates the next version, inserts the new encrypted row, marks the old active row decrypt-only, writes Audit, and commits. Revocation updates status and `revoked_at` with Audit in one transaction.

### 6. Exact snapshot resolve

Resolve accepts credential ID, version, owner, Provider, and KEK metadata. It loads that exact row, checks ownership/status/expiry, decrypts with matching AAD, and never falls back to another version or User. `last_used_at` updates only after successful decryption.

### 7. Temporary Provider Home

A context manager creates a unique directory under a Task root with mode `0700` and removes it in `finally`. It returns a minimal child environment: Qoder PAT/config dir or Codex API key/home. Secrets are never written to repository files or persisted in the Home.

### 8. Metadata-only HTTP identity

The current single API key acts as Bootstrap Owner for the User named by `BOOTSTRAP_USER_ID`; clients cannot supply User IDs. Routes return metadata and never accept update operations on ciphertext fields. Real authentication replaces this adapter later.

## Risks / Trade-offs

- **KEK loss makes credentials unrecoverable** → Fail closed, document backup requirements, and never store KEK/DEK plaintext.
- **AAD mismatch after metadata corruption** → Treat as decryption failure and audit a sanitized code.
- **Unchecked Secret activation** → Default validator is unavailable and returns 503.
- **Temporary Home leakage** → Context manager cleanup plus permission and environment tests.
- **Credential enumeration** → Trusted User scope and metadata-only responses.

## Migration Plan

No database migration is required. Add the cryptography dependency and configure `DATABASE_URL`, `BOOTSTRAP_USER_ID`, and a deployment KEK before enabling routes. Rollback removes routes/module; encrypted rows remain forward-compatible.

## Open Questions

None.

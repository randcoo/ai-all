# Provider Credential Lifecycle and Isolation Design

Status: proposed Wayfinder resolution asset
Scope: per-user Qoder/Codex credentials, local KEK envelope encryption, versioning, validation, temporary Provider Homes, rotation, revocation, Task snapshots, audit, and backup

## 1. Ownership and identity

- Every Provider Credential belongs to one User.
- Model Profiles belong to a Workspace and do not embed credentials.
- A Review Task snapshots the credential owner, credential ID/version, Provider, and key version.
- The same User + Provider may have only one `active` credential version.
- Secret plaintext never appears in Model Profiles, Review Tasks, API responses, logs, or Audit Events.

## 2. Encryption model

```mermaid
flowchart LR
    Secret[Provider Secret] -->|AES-256-GCM + fresh nonce + AAD| Ciphertext[(ciphertext)]
    DEK[Random 256-bit DEK] --> Ciphertext
    DEK -->|wrapped by KEK| Wrapped[(wrapped_dek)]
    KEK[Local 32-byte KEK] --> Wrapped
    Metadata[Credential ID / Owner / Provider / key versions] -->|AAD| Ciphertext
    Ciphertext --> DB[(PostgreSQL bytea)]
    Wrapped --> DB
```

- First version uses a deployment-managed local 32-byte KEK.
- KEK is injected through a read-only Kubernetes Secret file, never through command-line arguments or source code.
- Each credential generation uses a fresh random 256-bit DEK.
- AES-256-GCM uses a fresh 12-byte nonce and full 16-byte tag.
- AAD binds credential ID, owner User, Provider, AEAD, format version, DEK ID, and immutable KEK metadata.
- A KMS Adapter can replace local KEK wrapping later without changing the domain interface.

## 3. Storage contract

`integrations.provider_credentials` stores:

| Field | Purpose |
| --- | --- |
| `id` | Stable credential identity |
| `user_id`, `provider_code` | Ownership and Provider |
| `version` | Monotonic credential version |
| `status` | active / decrypt_only / revoked / expired |
| `ciphertext`, `nonce`, `wrapped_dek` | Binary envelope components |
| `kek_ref`, `kek_version`, `kek_material_id` | Immutable KEK metadata |
| `aead`, `format_version`, `dek_id` | Cryptographic format identity |
| `metadata` | Non-secret auth mode, expiry, masked hint |
| `last_used_at`, `rotated_at`, `revoked_at` | Lifecycle timestamps |

`integrations.credential_key_registry` stores only non-secret KEK metadata: reference, version, status, creation/retirement dates, and backup reference.

No plaintext KEK or DEK is stored in PostgreSQL.

## 4. Lifecycle

```mermaid
stateDiagram-v2
    [*] --> pending: submit secret
    pending --> active: validate and encrypt
    pending --> failed: validation or encryption error
    active --> decrypt_only: newer version activated
    decrypt_only --> retired: historical Tasks complete
    active --> revoked: user or admin revokes
    decrypt_only --> revoked: user or admin revokes
    active --> expired: provider expiry
    failed --> pending: retry
```

- Creation and rotation always create a new version.
- Activation is atomic after successful validation.
- Only one active version exists per User + Provider.
- Old versions remain decrypt-only for in-flight or historical Tasks.
- Retired versions are removed only after retention and backup obligations end.

## 5. Provider authentication

| Provider | Runtime secret | Temporary configuration |
| --- | --- | --- |
| Qoder | `QODER_PERSONAL_ACCESS_TOKEN` | Isolated `QODER_CONFIG_DIR` |
| Codex | `CODEX_API_KEY` | Isolated absolute `CODEX_HOME` |

ChatGPT browser login and Qoder Desktop login are not used by automated Workers.

## 6. Temporary Provider Home

- Each Review Task creates a fresh `0700` directory.
- The directory contains only the minimum Provider configuration required for that Task.
- Secrets are injected into the child process environment or a task-scoped file, never persisted in the repository.
- The directory is removed in `finally` after success, failure, timeout, or cancellation.
- Provider logs and caches are treated as sensitive and deleted with the directory.
- No credential directory is reused across Tasks.

## 7. Child-process isolation

The Worker builds a minimal environment for each Provider:

- Qoder receives Qoder credentials and review-root paths only.
- Codex receives `CODEX_API_KEY`, isolated `CODEX_HOME`, and read-only policy configuration only.
- GitHub, Nexa API, Webhook, and other Provider secrets are removed.
- Provider output is parsed and validated before persistence.
- Repository content, project config, MCP servers, hooks, and skills remain untrusted.

## 8. Validation

- Create/rotate performs a minimal Provider validation call before activation.
- Validation failure leaves no active credential.
- Full model, tool, and structured-output compatibility is tested through a Review Task smoke run.
- Validation errors are sanitized and never include Secret values.

## 9. Rotation

### Provider-token rotation

1. User submits a new Provider secret.
2. Nexa validates it.
3. A new credential version is encrypted and activated atomically.
4. The previous version becomes decrypt-only.
5. New Tasks snapshot the new version; running Tasks keep their snapshot.

### KEK rotation

1. Add the new KEK version as active for wrapping.
2. Keep old KEK versions decrypt-only.
3. Rewrap DEKs in bounded, idempotent batches.
4. Verify canary decryption and version counts.
5. Retire old KEK versions only after live data and backups are migrated or explicitly retained.

### DEK rotation

- Generate a new DEK for a credential version.
- Re-encrypt the Provider secret with a fresh nonce.
- Update wrapped DEK and cryptographic metadata atomically.

## 10. Revocation and expiry

- Revocation immediately blocks new Tasks.
- Running Provider processes cannot be safely recalled; they may finish, but retries fail.
- Historical decryption is blocked unless a narrowly scoped administrative recovery path is used.
- Revocation and expiry emit Audit Events.
- API responses show status and masked metadata only.

## 11. Review Task snapshot

A Task stores:

- credential ID and version;
- credential owner User ID;
- Provider code;
- KEK reference/version;
- credential status at creation.

At execution time, Nexa re-checks revocation/expiry and resolves the exact credential version. A Task never silently falls back to another User's credential or the current active version.

## 12. Audit events

- `credential.created`
- `credential.validated`
- `credential.activated`
- `credential.rotated`
- `credential.revoked`
- `credential.expired`
- `credential.decryption_failed`
- `credential.kek_rewrapped`

Audit metadata excludes plaintext, ciphertext, nonce, DEK, and KEK material.

## 13. Backup and recovery

- Database backups contain ciphertext and wrapped DEKs only.
- Backup must include KEK versions, key registry metadata, and recovery instructions.
- Restore drills verify canary decryption before production traffic.
- Loss of all usable KEK versions is treated as unrecoverable credential loss.
- Separate environment keys are mandatory.

## 14. Deep Provider Credential interface

| Operation | Responsibility |
| --- | --- |
| `create(user_id, provider, secret)` | Validate, encrypt, and activate a new version |
| `resolve(task_snapshot)` | Authorize, check status, decrypt, and prepare child environment |
| `rotate(user_id, provider, secret)` | Create and atomically activate a new version |
| `revoke(credential_id)` | Block future use and audit |
| `rewrap_deks(target_kek)` | Batch key rotation without plaintext persistence |
| `validate(credential_id)` | Minimal Provider compatibility check |

Callers do not implement AEAD, AAD, key-version routing, temporary directories, or secret redaction.

## 15. Deliberate deferrals

- Enterprise KMS/HSM adapter.
- ChatGPT account authentication for Workers.
- Cross-region key replication.
- Automated credential expiry renewal.
- User-facing credential recovery without administrator approval.

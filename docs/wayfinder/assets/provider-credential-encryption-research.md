# Provider credential encryption research

Checked **2026-11-29** against current primary documentation. This is fact-finding for the [research ticket](../tickets/research-provider-credential-encryption.md), not a product decision. It does not change the ticket, map, schema, or application code. The proposed [PostgreSQL schema](postgresql-schema-design.md) already requires secret values to remain outside domain rows and permits only ciphertext, key version, and metadata.

## Concise fact baseline

- **Use application-level envelope encryption.** Encrypt each Provider credential with a random data-encryption key (DEK), then wrap that DEK with a key-encryption key (KEK). Store the wrapped DEK with the ciphertext; keep the KEK outside PostgreSQL. This is the envelope model documented by AWS KMS and the AWS Encryption SDK.[kms-envelope][esdk-concepts]
- **Default AEAD: AES-256-GCM** with a 32-byte DEK, fresh 12-byte nonce for every encryption, full 16-byte tag, and non-empty associated data (AAD) binding the credential to its owner and cryptographic metadata. Python `cryptography` provides `AESGCM`; its API warns never to reuse a nonce with a key.[pyca-aead] RFC 5116 specifies the same 12-byte nonce and 16-byte tag for AES-256-GCM and explains the severe consequences of nonce reuse.[rfc5116]
- **XChaCha20-Poly1305 is a reasonable alternative**, not a reason to weaken key management. PyNaCl's current `Aead` API uses XChaCha20 with a 32-byte key, 24-byte nonce, optional AAD, and automatic random nonces; its larger nonce space makes accidental random-nonce collision less likely.[pynacl-secret] AES-GCM remains the simpler interoperability default for a Python/PostgreSQL service.
- **If nonce uniqueness cannot be relied upon, choose a misuse-resistant construction.** `cryptography` supports AES-GCM-SIV since 42.0.0 and AES-SIV since 37.0.0.[pyca-aead] RFC 8452 defines AES-GCM-SIV as nonce-misuse resistant, at the cost of a two-pass encryption and possible equality leakage on repeated nonce.[rfc8452] Do not use deterministic SIV merely to support credential lookup: deterministic encryption reveals equality.
- **Version the KEK reference, not just “the master key.”** Persist an immutable key ARN/resource name or local key ID, its version, the AEAD identifier, envelope-format version, nonce, ciphertext, and wrapped DEK. Include those immutable values in AAD. Mutable aliases, display names, and unversioned JSON are not stable key identifiers or canonical AAD.
- **Separate three rotations:** KEK rotation changes the wrapping key; DEK rotation changes the per-credential data key; Provider-token rotation changes the user's actual Qoder/Codex secret. AWS KMS rotation changes only current KEK material—it does **not** rotate DEKs or re-encrypt protected data.[aws-rotate]
- **Inject the KEK through KMS/workload identity where possible.** The application should hold a key reference and short-lived KMS credentials, not exportable master-key bytes. EKS IRSA associates an IAM role with a Kubernetes service account and avoids distributing long-lived AWS credentials to containers.[irsa] Boto3's default provider chain supports web identity and does not recommend hard-coded credentials.[boto3-creds]
- **A database backup alone is not a recoverable credential backup.** `pg_dump` creates an internally consistent database snapshot, but an externally managed KEK, its old versions, policies, and the application's decryption code are not part of that dump.[pg-dump] Deleting an AWS KMS key is irreversible and makes protected data unrecoverable.[aws-delete]
- **Do not use `pgcrypto` raw encryption as the credential AEAD.** Its raw API supports CBC/CFB/ECB, explicitly provides no integrity checking, and requires callers to manage IVs. PostgreSQL therefore recommends application-side cryptography when the database administrator must not be trusted with plaintext.[pgcrypto]
- **Python support is mature.** The smallest custom design is `cryptography` plus a KMS client and Psycopg. Psycopg 3 maps Python `bytes`, `bytearray`, and `memoryview` to PostgreSQL `bytea` and returns `bytea` as `bytes`.[psycopg-adapt] AWS Encryption SDK, PyNaCl, hvac, and the Google Cloud KMS client are viable higher-level or alternative integrations.[esdk-python][pynacl-secret][hvac-transit][gcp-kms-python]

## Recommended construction

```mermaid
flowchart LR
    P[Provider secret] -->|AES-256-GCM + fresh nonce + AAD| C[Ciphertext and tag]
    D[Random 256-bit DEK] --> C
    D -->|KMS GenerateDataKey| W[Wrapped DEK]
    K[KEK in KMS or HSM] --> W
    C --> DB[(PostgreSQL bytea)]
    W --> DB
    M[Owner, Provider, credential ID, key ref/version, format] -->|authenticated, not encrypted| C
    DB -->|Decrypt wrapped DEK| D
    D -->|AEAD decrypt| P
```

### Write path

1. Authorize the user/Workspace and accept the Provider secret over a protected channel. Never log it or place it in a Review Job snapshot.
2. Resolve the **active immutable KEK reference**. With AWS KMS, call `GenerateDataKey` with `KeySpec=AES_256` and a non-secret encryption context. The response contains plaintext DEK, wrapped DEK (`CiphertextBlob`), key ARN, and key-material identifier; AWS instructs the caller to erase the plaintext DEK after use and store only the wrapped copy with the data.[kms-generate]
3. Generate a fresh 12-byte nonce with a CSPRNG. Encrypt the exact secret bytes with AES-256-GCM and canonical AAD. Store the returned ciphertext with its 16-byte tag appended, as `cryptography` documents.[pyca-aead]
4. Persist ciphertext, nonce, wrapped DEK, and immutable metadata in one transaction. Do not persist the plaintext DEK.
5. Return only non-secret metadata. A worker that needs the Provider calls the credential service; decrypted plaintext should live only as long as needed to configure the isolated Provider subprocess.

### Read path

1. Load the row and reconstruct AAD from its immutable identity and cryptographic fields.
2. Resolve the stored KEK reference/version. With KMS, unwrap the DEK using the same encryption context used during wrapping; AWS requires an exact case-sensitive context match.[kms-generate]
3. AEAD-decrypt. Treat `InvalidTag`, unknown format/algorithm, missing key, wrong AAD, and KMS denial as **fail-closed** errors. Do not return partial plaintext or include ciphertext/key material in error logs.[pyca-aead]

### PostgreSQL storage contract

Use `bytea` for binary values rather than text/Base64/JSONB. PostgreSQL defines `bytea` for arbitrary octets, and Psycopg adapts Python binary objects to it.[pg-bytea][psycopg-adapt]

| Field | Suggested type | Purpose |
| --- | --- | --- |
| `credential_id` | `uuid` | Stable identity included in AAD; never reuse across credentials. |
| `workspace_id`, `owner_user_id`, `provider` | existing relational types | Authorization and tenant binding; included in AAD. |
| `ciphertext` | `bytea` | AEAD output including the 16-byte tag. |
| `nonce` | `bytea` | 12 bytes for AES-GCM; public but required for decryption. |
| `wrapped_dek` | `bytea` | KMS-wrapped DEK or the encrypted-DEK portion of a vetted envelope message. |
| `kek_ref` | `text` | Immutable KMS key ARN/resource name, Vault key name, or local key ID. Do not store only a mutable alias. |
| `kek_version` | `text` | Application key version; Cloud KMS version path where applicable; Vault `vN`; local monotonically increasing version. |
| `kek_material_id` | `text`, nullable | AWS `KeyMaterialId` for audit/rotation evidence; not an application-selectable decryption key.[kms-generate] |
| `aead` | `text` | Explicit identifier such as `AES-256-GCM`; never infer solely from key length. |
| `format_version` | `smallint` | Envelope/AAD serialization version, included in AAD. |
| `dek_id` | `uuid` | Random non-secret identifier for this DEK generation; useful for audit and AAD. |
| `status`, `created_at`, `rotated_at`, `last_used_at` | existing types | Lifecycle and audit metadata; mutable timestamps are not AAD. |

A single self-describing envelope `bytea` is also valid, but keep key-reference/version columns separately for routing, rotation queries, and constraints. If using AWS Encryption SDK, its encrypted message already packages ciphertext, encrypted data keys, algorithm ID, encryption context, and optionally a signature; store that message as `bytea` and retain indexable rotation metadata alongside it.[esdk-concepts]

Maintain a separate key registry containing only metadata: `kek_ref`, `kek_version`, status (`active`, `decrypt_only`, `retired`), creation/retirement dates, and protected-backup reference. **No plaintext KEK belongs in this table.**

### AAD contract

AAD should be unambiguous and reproducible. RFC 5116 requires multi-field AAD to be uniquely parseable, for example with fixed-width fields or lengths, and notes that AAD is not confidential.[rfc5116]

Recommended domain-separated fields:

- fixed domain string and `format_version`;
- `credential_id`, `workspace_id`, `owner_user_id`, `provider`;
- `aead`, `kek_ref`, `kek_version`, and `dek_id`.

Do not include token values, email/display names, mutable aliases, current timestamps, or ordinary JSON whose key order/escaping might change. The same AAD must also be supplied as the KMS encryption context where the KMS integration supports it. AWS treats encryption context as non-secret AAD and warns that it can appear in CloudTrail logs.[kms-generate]

## AEAD comparison

| Choice | Parameters and Python support | Security/operational trade-off | Fit for Nexa |
| --- | --- | --- | --- |
| **AES-256-GCM** | 32-byte key; 12-byte nonce recommended; 16-byte tag. `cryptography.hazmat.primitives.ciphers.aead.AESGCM`, available since cryptography 2.0.[pyca-aead] | Widely standardized and hardware-accelerated. Nonce reuse with the same key compromises confidentiality and authenticity; the application must guarantee fresh nonces.[rfc5116] | **Default.** Pair with a new DEK per credential generation and a fresh random nonce per write. |
| **XChaCha20-Poly1305** | 32-byte key; 24-byte nonce; Poly1305 16-byte tag. PyNaCl `nacl.secret.Aead` uses XChaCha20, supports AAD, and generates random nonces by default.[pynacl-secret][rfc8439] | Larger random-nonce space; good on systems without AES acceleration. Still requires nonce uniqueness and an organizational algorithm policy that permits it. | Strong alternative if already using PyNaCl or specifically avoiding AES hardware assumptions. |
| **ChaCha20-Poly1305** | 32-byte key; 12-byte nonce; 16-byte tag. `cryptography` `ChaCha20Poly1305`.[pyca-aead][rfc8439] | Standardized and fast in software, but retains the 96-bit nonce discipline of GCM. | Viable, but no clear advantage over AES-GCM for this server-side workload. |
| **AES-GCM-SIV** | AES-128/192/256; 12-byte nonce; 16-byte tag. `cryptography` `AESGCMSIV` since 42.0.0; depends on OpenSSL support.[pyca-aead] | Nonce-misuse resistant; two-pass encryption; repeated nonce can reveal equal plaintexts. RFC 8452 still recommends random nonces.[rfc8452] | Defense-in-depth option if nonce management is a material concern. |
| **AES-SIV, nonce-based** | AES-256 uses a 512-bit key split into encryption/MAC keys; random nonce at least 128 bits. `cryptography` `AESSIV` since 37.0.0.[pyca-aead][rfc5297] | Misuse resistant but slower; without a nonce it is deterministic and leaks equality. | Only with an explicit nonce and a documented reason; not the default. |
| **PostgreSQL `pgcrypto` raw encrypt** | AES CBC/CFB/ECB; no AEAD/AAD API.[pgcrypto] | No integrity checking; caller manages IVs; plaintext passes through the database server. | **Reject for credential storage.** Use PostgreSQL only as the ciphertext store. |

Other `cryptography` AEAD classes exist, but they do not solve a Nexa-specific requirement better than the choices above. The important distinction is that the **DEK AEAD algorithm and the KEK wrapping algorithm are separate**; choosing XChaCha20 does not prevent KMS from wrapping its DEK.

## KEK options and version semantics

| Option | Application holds | Rotation behavior | Backup implication |
| --- | --- | --- | --- |
| **AWS KMS + local AEAD** | KMS key ARN, wrapped DEK, short-lived AWS credentials | Automatic/on-demand rotation keeps the same logical key/ARN and old material remains usable for decryption. It does not rotate DEKs. Manual rotation to a new key requires rewrapping DEKs.[aws-rotate][kms-reencrypt] | KMS key, old material, policy, IAM, and Region availability must survive restore. |
| **AWS Encryption SDK** | Encrypted message; SDK/keyring configuration | Default is a unique DEK per message; KMS wrapping keys and keyrings select the KEK. Python 4.x uses keyrings with the MPL; legacy master-key providers are deprecated.[esdk-python][esdk-concepts] | Message carries encrypted DEKs and algorithm metadata, but access to a valid wrapping key is still required. |
| **Google Cloud KMS + local AEAD** | Cloud KMS key/version resource name, wrapped DEK, ADC credentials | Rotation creates a new primary key version; old versions remain available for decryption until destroyed. Re-encrypt before destroying versions that retained backups still need.[gcp-rotate] The current Python client is stable and supports Python 3.10+.[gcp-kms-python] | Key versions, IAM, location, and key registry must be retained with the database backup. |
| **Vault Transit** | `vault:vN:...` ciphertext and a scoped Vault token | Ciphertext prefix identifies key version. Rotation makes new encryptions use the new version; `rewrap` upgrades ciphertext without returning plaintext. `min_decryption_version` can block old versions.[vault-transit][hvac-transit] | Vault barrier/seal state and Transit key versions must be recoverable. Transit is encryption-as-a-service, not a DEK held by the app. |
| **Application-managed local KEK** | Raw 32-byte KEK in process memory | Application registry selects `active`/`decrypt_only`; batch unwrap-and-rewrap is required. | Requires a separately protected, tested key backup/escrow. Loss of the KEK means loss of all wrapped DEKs. |
| **Tink Python keysets** | Keyset handle and ciphertext | Keysets support a primary key and rotation while retaining old keys for decryption.[tink-keysets] | Plaintext keysets must themselves be KMS-wrapped. **Not preferred for a new Python dependency:** the Tink repository was archived on 2024-04-17 and is read-only.[tink-archive] |

For every option, store the key reference that was actually used at encryption time. Do not resolve old rows through a mutable “current key” alias. Cloud-managed internal material versions may be opaque (AWS), explicit in a resource path (Google Cloud), embedded in ciphertext (Vault), or an application integer (local KEK); the row contract above accommodates all four.

## Master-key injection

### Preferred: KMS/HSM with workload identity

- Configure only the immutable KEK reference and environment in application configuration. On EKS, associate a narrowly scoped IAM role with a dedicated Kubernetes service account; IRSA provides least-privilege, credential isolation, and CloudTrail auditability.[irsa]
- Let Boto3 use its default credential chain, including assume-role-with-web-identity. Do not embed AWS credentials in source or images.[boto3-creds]
- Restrict the runtime identity to the required key and operations: data-key generation, decrypt, and—if used—re-encryption. Keep key administration and deletion on a separate operator identity.
- Use separate KEKs for development, staging, and production. A wrong-environment key must fail, never fall back to a shared default.
- Treat KMS availability as part of credential availability. Fail closed on denial/outage; do not cache plaintext DEKs globally merely to mask an outage.

### Self-managed fallback

If Nexa must hold a local KEK:

- Generate 32 random bytes; encode only for transport, then decode and validate exact length at startup. Missing, malformed, or unversioned key configuration is a startup error.
- Inject through a secrets manager or a Kubernetes Secret mounted as a read-only file in only the credential-service container. Kubernetes documents both file and environment injection, but Secrets are unencrypted in etcd by default; enable encryption at rest, least-privilege RBAC, container-scoped access, and consider an external secret store.[k8s-secrets]
- Prefer a file mount over a general environment variable to reduce accidental process-environment disclosure. Never put the KEK in a command-line argument, image layer, repository, database row, log, trace, or test fixture.
- Keep old key versions until migration and backup-retention obligations end. Restart or explicitly reload when rotating a mounted local key; subPath mounts do not receive automatic Secret updates.[k8s-secrets]
- Do not claim reliable Python memory zeroization. Minimize plaintext-key lifetime and copies; KMS/HSM is the stronger boundary.

Vault Transit is a different fallback: the application sends plaintext to Vault over TLS and stores only Vault ciphertext. It reduces application crypto code but adds a network dependency and requires Vault authentication, policy, seal, and snapshot recovery.[vault-transit]

## Rotation runbook

### 1. KEK rotation

1. Create/provision the new KEK version as `active` for encryption and permit the old version to remain `decrypt_only`.
2. Deploy code that can decrypt both versions before changing the active version. Verify IAM/KMS policy on both.
3. Rewrap each stored DEK under the new KEK. For AWS KMS-produced wrapped DEKs, `ReEncrypt` performs decrypt-and-re-encrypt entirely within KMS and cannot process AWS Encryption SDK message formats.[kms-reencrypt] Vault `rewrap` similarly avoids returning plaintext.[vault-transit] Other integrations unwrap and wrap in the application.
4. Process bounded, idempotent batches; update row metadata transactionally; record progress and failures without secret values. Keep AAD unchanged except for fields whose new values are deliberately re-encrypted.
5. Verify counts by old/new key version, decrypt a representative canary set, and confirm zero live rows still require the old KEK.
6. Retire the old KEK only after all live rows **and every backup that must remain restorable** have been migrated or explicitly retained. Never schedule deletion while a retained backup references it.

AWS automatic rotation is transparent for old ciphertext and defaults to annual rotation for symmetric customer-managed keys with KMS-generated material; on-demand rotation is also supported. That convenience does not eliminate application DEK rotation or migration to a new key ARN.[aws-rotate]

### 2. DEK rotation

Generate a new DEK and nonce, decrypt with the old DEK, and re-encrypt the Provider secret. Rewrapping the old DEK under a new KEK is not DEK rotation. A new DEK per credential generation plus a new nonce per write keeps AES-GCM usage small and avoids shared-DEK operational coupling. Do not enable broad data-key caching for low-volume credential records; AWS recommends a new data key per encryption by default and cautious use of caching only for measured performance needs.[esdk-caching]

### 3. Provider-token rotation and revocation

Changing a Qoder/Codex token is a credential update, not a KEK event. Revoke the old token at the Provider when possible, create a new DEK/nonce/ciphertext, atomically replace the active credential, mark the old credential `revoked`, and emit a redacted audit event. Never retain the old plaintext “just in case.”

### 4. Compromise response

- **DEK compromise:** re-encrypt affected credentials with new DEKs; KEK rotation alone is insufficient.
- **KEK compromise:** provision a new KEK, dual-read, rewrap/re-encrypt all affected data, then retire the compromised key after backup migration.
- **Runtime identity compromise:** revoke/rotate the workload identity immediately, audit KMS/Vault access, and keep data-key material out of logs.
- **Unknown key version:** fail closed and alert; never try arbitrary keys or silently downgrade encryption.

## Backup and restore

A recoverable backup set has four parts:

1. **Consistent PostgreSQL snapshot.** `pg_dump` produces an internally consistent snapshot; custom archives restore with `pg_restore`.[pg-dump]
2. **Key material/service state.** KMS keys and all required historical versions, or Cloud KMS versions, or Vault Transit/barrier/seal state, or protected local-KEK escrow. A database snapshot does not contain these external dependencies.
3. **Key registry and configuration.** Immutable key references/versions, lifecycle status, IAM/key policies, envelope/AAD format, AEAD identifier, and application version capable of decrypting each historical format.
4. **Recovery procedure and canaries.** Restore into an isolated environment and decrypt non-production canaries for every retained key version before declaring success. Verify both current and pre-rotation rows; do not print plaintext.

Operational rules:

- Align database and key-registry recovery points. Restoring an older key registry against a newer database can orphan new key versions; restoring a newer registry against an older database can lose decryption routing.
- Test restores across the actual target Region/account/key location, not only in the primary environment.
- Retain old keys for the full backup-retention period. Once no retained backup needs an old version, re-encrypt or archive according to policy before destruction.
- AWS KMS deletion has a 7–30 day waiting period and is irreversible; a key pending deletion cannot perform cryptographic operations.[aws-delete] Vault key trimming permanently deletes older versions.[hvac-transit]
- Backups remain sensitive even when ciphertext is protected: metadata, wrapped DEKs, key references, and tenant relationships must have restricted access and integrity protection.

## Python/library support

| Library | Current documented support | Use in this design |
| --- | --- | --- |
| **`cryptography`** | `AESGCM`, `ChaCha20Poly1305`, `AESGCMSIV`, `AESSIV`; associated data; `InvalidTag` on authentication failure. The module is explicitly “hazardous materials,” so centralize and test it.[pyca-aead] | Recommended primitive for a small custom envelope. Pin a current version and validate the deployed OpenSSL/provider supports the selected suite. |
| **PyNaCl** | `SecretBox` (XSalsa20-Poly1305) and `Aead` (XChaCha20-Poly1305); 32-byte keys; 24-byte nonces; `Aead` supports AAD.[pynacl-secret] | Good XChaCha alternative. `SecretBox` is not the preferred API when tenant-binding AAD is required. |
| **Boto3 + AWS KMS** | `GenerateDataKey`, `Decrypt`, `ReEncrypt`; default credential chain includes web identity and temporary credentials.[kms-generate][kms-reencrypt][boto3-creds] | Direct KMS wrapping with `cryptography`; preferred when Nexa wants explicit control of row metadata. |
| **AWS Encryption SDK for Python** | Current docs show Python 3.10+, `cryptography >=3.4.6`, `boto3`, recommended MPL, `EncryptionSDKClient`, keyrings, encryption context, and default key-commitment policy. Legacy master-key providers are deprecated.[esdk-python] | Prefer when a vetted portable message format, key commitment, signing, and multi-keyring support outweigh added dependency/format complexity. |
| **hvac / Vault Transit** | `create_key`, `rotate_key`, `encrypt_data`, `decrypt_data`, `rewrap_data`, `generate_data_key`, AAD, key-version configuration, backup/restore, and trim.[hvac-transit] | Encryption-as-a-service alternative. Requires scoped Vault identity and reliable Vault recovery. |
| **Google Cloud KMS Python client** | Stable client, current repository supports Python 3.10+ including 3.14 and uses Google application-default authentication.[gcp-kms-python] | Cloud KMS equivalent to Boto3; application AEAD remains separate. |
| **Tink Python** | Keyset/primary-key model is documented, but the source repository is archived and read-only since 2024-04-17.[tink-keysets][tink-archive] | Do not select as a new Python dependency without an explicit maintenance decision. |
| **Psycopg 3** | Python binary objects adapt to `bytea`; results return as `bytes` by default.[psycopg-adapt] | Store ciphertext/nonce/wrapped DEK as bound binary parameters, not interpolated strings. |

**Practical recommendation:** use `cryptography` AES-256-GCM plus Boto3 KMS and Psycopg behind a narrow credential-crypto interface. If Nexa standardizes on AWS and wants a vetted envelope/message format rather than custom serialization, evaluate AWS Encryption SDK Python instead. Keep the interface algorithm- and KEK-provider-aware so either path can coexist during migration.

## Verification checklist

Before implementation is accepted:

- round-trip Qoder and Codex secrets, including empty/Unicode/long values and exact byte preservation;
- tamper each of ciphertext, tag, nonce, wrapped DEK, key reference/version, owner, Workspace, Provider, credential ID, and format version independently—every case must fail closed;
- swap complete encrypted rows between users/Workspaces—AAD must reject the swap;
- test wrong key, missing key, disabled key, unknown algorithm/format, and malformed lengths;
- property-test nonce uniqueness across processes/restarts and confirm no DEK/nonce reuse after database restore;
- run published algorithm test vectors plus round-trip/negative tests for the selected library;
- exercise dual-read, interrupted batch rewrap, retry/idempotency, zero-old-row verification, and rollback;
- restore a database backup with historical key versions and decrypt canaries;
- scan logs, traces, API responses, job snapshots, test fixtures, and audit events for plaintext secrets, DEKs, KEKs, and authorization material.

## Decisions still required

This research does not choose the cloud/key manager, FIPS/algorithm policy, key location/Region, rotation periods, backup-retention period, or whether Nexa accepts Vault as a network dependency. Those choices belong in the follow-on [Provider credential lifecycle decision](../tickets/choose-provider-credential-lifecycle.md).

[rfc5116]: https://www.rfc-editor.org/rfc/rfc5116.html
[rfc8439]: https://www.rfc-editor.org/rfc/rfc8439.html
[rfc8452]: https://www.rfc-editor.org/rfc/rfc8452.html
[rfc5297]: https://www.rfc-editor.org/rfc/rfc5297.html
[pyca-aead]: https://cryptography.io/en/latest/hazmat/primitives/aead/
[pynacl-secret]: https://pynacl.readthedocs.io/en/latest/secret/
[kms-envelope]: https://docs.aws.amazon.com/kms/latest/developerguide/kms-cryptography.html
[kms-generate]: https://docs.aws.amazon.com/kms/latest/APIReference/API_GenerateDataKey.html
[kms-reencrypt]: https://docs.aws.amazon.com/kms/latest/APIReference/API_ReEncrypt.html
[aws-rotate]: https://docs.aws.amazon.com/kms/latest/developerguide/rotate-keys.html
[aws-delete]: https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html
[esdk-concepts]: https://docs.aws.amazon.com/encryption-sdk/latest/developer-guide/concepts.html
[esdk-python]: https://aws-encryption-sdk-python.readthedocs.io/en/latest/
[esdk-caching]: https://docs.aws.amazon.com/encryption-sdk/latest/developer-guide/data-key-caching.html
[irsa]: https://docs.aws.amazon.com/eks/latest/userguide/iam-roles-for-service-accounts.html
[boto3-creds]: https://docs.aws.amazon.com/boto3/latest/guide/credentials.html
[gcp-rotate]: https://docs.cloud.google.com/kms/docs/key-rotation
[gcp-kms-python]: https://github.com/googleapis/google-cloud-python/tree/main/packages/google-cloud-kms
[vault-transit]: https://developer.hashicorp.com/vault/docs/secrets/transit
[hvac-transit]: https://python-hvac.org/en/stable/usage/secrets_engines/transit.html
[tink-keysets]: https://developers.google.com/tink/design/keysets
[tink-archive]: https://github.com/tink-crypto/tink
[k8s-secrets]: https://kubernetes.io/docs/concepts/configuration/secret/
[pg-bytea]: https://www.postgresql.org/docs/current/datatype-binary.html
[pg-dump]: https://www.postgresql.org/docs/current/backup-dump.html
[pgcrypto]: https://www.postgresql.org/docs/current/pgcrypto.html
[psycopg-adapt]: https://www.psycopg.org/psycopg3/docs/basic/adapt.html

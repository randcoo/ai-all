# integrations/provider-credentials Specification

## Purpose

Defines how Nexa stores, validates, rotates, revokes, and resolves per-user Qoder/Codex credentials without exposing Secret material. It ensures future Review Tasks can use an exact credential version with cryptographic integrity and process isolation.

## Requirements

### Requirement: Per-user versioned credentials

The system SHALL create a new immutable credential version for each create or rotate operation and SHALL allow only one active version per User and Provider.

#### Scenario: First credential creation

- **WHEN** a User creates a validated Qoder credential
- **THEN** version 1 is stored as active
- **AND** no plaintext Secret is persisted

#### Scenario: Concurrent activation

- **WHEN** two versions attempt to become active for the same User and Provider
- **THEN** the database partial unique constraint rejects the second activation

### Requirement: AES-256-GCM envelope encryption

The system SHALL encrypt each Secret with a fresh random 256-bit DEK and AES-256-GCM using a fresh 12-byte nonce and full 16-byte tag, then wrap the DEK with the local KEK.

#### Scenario: Encrypt and decrypt round trip

- **WHEN** a valid Secret is encrypted and resolved with the same KEK
- **THEN** the resolved Secret matches the original bytes
- **AND** the stored row contains ciphertext, nonce, and wrapped DEK rather than plaintext

#### Scenario: Tampered ciphertext

- **WHEN** stored ciphertext or nonce is modified
- **THEN** decryption fails closed
- **AND** no Secret is returned

### Requirement: AAD and key metadata binding

The system SHALL bind credential ID, owner, Provider, AEAD, format version, DEK ID, and KEK reference/version/material ID into authenticated associated data.

#### Scenario: Credential metadata is changed

- **WHEN** an encrypted credential row is copied to a different credential ID, owner, Provider, or KEK version
- **THEN** decryption fails authentication

### Requirement: Validation before activation

The system SHALL validate a submitted Secret through the Provider validation interface before encryption and atomic activation.

#### Scenario: Provider rejects Secret

- **WHEN** validation fails
- **THEN** no new active credential version is created
- **AND** the previous active version remains unchanged

#### Scenario: Validator unavailable

- **WHEN** no real Provider validator is configured
- **THEN** the system returns 503 `credential.validation_unavailable`
- **AND** it does not activate an unchecked Secret

### Requirement: Atomic rotation

The system SHALL atomically activate a new validated version and mark the previous active version decrypt-only.

#### Scenario: Successful rotation

- **WHEN** a User rotates a Provider Secret
- **THEN** the new version becomes active
- **AND** the previous version remains decrypt-only for exact historical resolution
- **AND** both changes commit in one transaction

### Requirement: Revocation and expiry block future use

The system SHALL prevent new resolution of revoked or expired credentials and SHALL re-check status at resolution time.

#### Scenario: Revoke active credential

- **WHEN** an active credential is revoked
- **THEN** new Task resolution fails with `credential.revoked`
- **AND** no fallback to another User or current active version occurs

#### Scenario: Expired credential

- **WHEN** a credential expiry is in the past
- **THEN** resolution fails with `credential.expired`

### Requirement: Exact-version resolution

The system SHALL resolve only the credential ID/version/owner/Provider/KEK metadata supplied by a Task snapshot.

#### Scenario: Snapshot requests old version

- **WHEN** a Task snapshot references a decrypt-only historical version
- **THEN** resolution uses that exact version
- **AND** it does not silently substitute the active version

### Requirement: Metadata-only API and audit

The system SHALL return only non-secret credential metadata and SHALL redact Secret, ciphertext, nonce, DEK, and KEK material from API and Audit payloads.

#### Scenario: List credentials

- **WHEN** a User lists credentials
- **THEN** the response contains ID, Provider, version, status, masked hint, key version, and timestamps only

#### Scenario: Credential mutation

- **WHEN** create, rotate, revoke, or resolve succeeds or fails
- **THEN** a redacted Audit Event is recorded without cryptographic material

### Requirement: Temporary Provider Home isolation

The system SHALL create a fresh `0700` Temporary Provider Home for each resolution and SHALL remove it on success, failure, timeout, or cancellation.

#### Scenario: Provider environment projection

- **WHEN** a Qoder credential is resolved for a Task
- **THEN** the child environment contains `QODER_PERSONAL_ACCESS_TOKEN` and an isolated `QODER_CONFIG_DIR`
- **AND** GitHub, Nexa API, Webhook, and unrelated Provider Secrets are absent

#### Scenario: Codex environment projection

- **WHEN** a Codex credential is resolved for a Task
- **THEN** the child environment contains `CODEX_API_KEY` and an isolated absolute `CODEX_HOME`
- **AND** browser login state is not used

### Requirement: Trusted identity and unavailable dependencies

The system SHALL derive the User from trusted authentication context and SHALL return 503 when Runtime storage, KEK, or Bootstrap identity is unavailable.

#### Scenario: Client supplies another User ID

- **WHEN** a request attempts to select a User through a client-controlled header or body
- **THEN** the system ignores it and uses the trusted actor identity

#### Scenario: KEK missing

- **WHEN** credential encryption or decryption is requested without a usable KEK
- **THEN** the system returns 503 `credential.kek_unavailable`
- **AND** no Secret is written or returned

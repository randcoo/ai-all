---
title: "Research per-user Provider credential encryption"
label: wayfinder:research
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by: []
---

## Question

What practical application-level envelope-encryption approach should protect per-user Qoder and Codex credentials in PostgreSQL? Compare authenticated-encryption choices, key-version storage, master-key injection, rotation, backup/restore, and Python library support, with authoritative sources.

## Resolution

Research completed in [Provider credential encryption research](../assets/provider-credential-encryption-research.md).

Key facts:

- Use application-level envelope encryption with a per-credential DEK and externally managed KEK.
- Default AEAD is AES-256-GCM with fresh 12-byte nonces and domain-separated AAD.
- Store ciphertext, nonce, wrapped DEK, immutable key reference/version, AEAD, and format version as `bytea`/metadata.
- Keep plaintext KEK outside PostgreSQL; prefer KMS/HSM workload identity, with a protected local-key fallback.
- Separate KEK rotation, DEK rotation, and Provider token rotation.
- Database backup must be paired with retained key versions, policies, and recovery documentation.
- PostgreSQL `pgcrypto` raw encryption is not an AEAD substitute.

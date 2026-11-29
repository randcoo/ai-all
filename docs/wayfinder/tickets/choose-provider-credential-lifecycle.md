---
title: "Choose Provider credential lifecycle and isolation"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - research-provider-credential-encryption
  - research-codex-cli-capabilities
---

## Question

How should per-user Provider credentials be created, validated, attached to Model Profiles, snapshotted by Review Jobs, rotated, revoked, and isolated for Qoder and Codex subprocesses? Decide ciphertext metadata, credential ownership, temporary config-directory handling, failure behavior, and audit events without exposing Secret values.

## Resolution

The Provider Credential lifecycle is resolved as follows:

- Credentials are per-User and versioned; Model Profiles do not embed them.
- First version uses AES-256-GCM envelope encryption with per-credential DEKs and a deployment-managed local KEK.
- Ciphertext, nonce, wrapped DEK, KEK reference/version, AEAD, format version, and DEK ID are stored separately.
- A non-secret Credential Key Registry tracks KEK lifecycle and backup references.
- Only one active version exists per User + Provider; old versions become decrypt-only.
- Qoder uses a PAT; Codex uses an API key. Desktop/ChatGPT browser login is excluded from Workers.
- Each Task receives a fresh `0700` Temporary Provider Home that is deleted after execution.
- Create/rotate validates the Provider before atomic activation.
- Revocation blocks new Tasks immediately; running processes may finish but retries fail.
- Review Tasks snapshot exact credential ID/version/owner/key metadata and re-check status at execution.
- KEK, DEK, and Provider-token rotations are separate; backup requires retained key versions and recovery documentation.
- All lifecycle actions emit redacted Audit Events.

Full design: [Provider Credential Lifecycle and Isolation Design](../assets/provider-credential-design.md).

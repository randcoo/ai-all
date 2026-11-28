---
title: "Choose Provider credential lifecycle and isolation"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: open
assignee: null
blocked_by:
  - research-provider-credential-encryption
  - research-codex-cli-capabilities
---

## Question

How should per-user Provider credentials be created, validated, attached to Model Profiles, snapshotted by Review Jobs, rotated, revoked, and isolated for Qoder and Codex subprocesses? Decide ciphertext metadata, credential ownership, temporary config-directory handling, failure behavior, and audit events without exposing Secret values.

---
title: "Choose Settings resource and precedence model"
label: wayfinder:grilling
parent: nexa-postgres-settings-map
status: closed
assignee: null
blocked_by:
  - choose-postgresql-schema-and-ownership
---

## Question

How should global defaults, Workspace overrides, per-user Provider credentials, and Review Job snapshots be represented and validated? Decide typed setting keys, value schemas, precedence, feature-flag behavior, secret-reference handling, API boundaries between Agent Runner and platform Settings, and standard error responses.

## Resolution

The Settings design is resolved as follows:

- A global `platform.settings` module owns Registry, validation, precedence, Feature Flags, snapshots, audit, and the `/api/settings/v1` HTTP surface.
- Setting Keys are code-registered, namespaced, typed, and unknown keys are rejected.
- Registry defaults are code-defined; database rows store only Global/Workspace overrides.
- Precedence is Review Snapshot → Workspace → Global → Registry Default; deleting an override reveals the next level.
- Feature Flags inherit Global → Workspace → Registry Default and default core Review to disabled until setup completes.
- Generic Settings store resource references, never Secret plaintext/ciphertext. Dedicated Credential resources own encryption, masking, rotation, revocation, and audit.
- Reads return effective value, source, schema version, override status, and ETag. Writes require `If-Match`; conflicts return 409.
- Errors use RFC 9457 `application/problem+json` with stable codes and field errors.
- Global writes are Owner-only; Workspace writes are Owner/Admin; Member is read-only. User-level generic Settings are deferred.
- Menu structure is code-registered; Settings/Feature Flags control visibility and enablement, not arbitrary menu JSON.
- Global scope includes menu/function master switches, Provider Catalog, gh CLI runtime policy, default language/Worker capacity, and audit defaults. Workspace scope includes GitHub binding, repositories, Model/Prompt/Skill defaults, Review policy, polling, and Worker overrides.
- gh CLI supports managed online installation from official releases only, with version allowlist, checksum/signature verification, non-root extraction, PVC storage, atomic activation, self-check, audit, manual update by default, image fallback, and rollback.

Full design: [Nexa Settings Resource Design](../assets/settings-resource-design.md).

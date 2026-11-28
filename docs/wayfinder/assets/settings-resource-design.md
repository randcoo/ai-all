# Nexa Settings Resource Design

Status: proposed Wayfinder resolution asset
Scope: global Settings module, Setting Registry, precedence, Feature Flags, Secret references, API contract, menu control, and managed gh CLI runtime

## 1. Core model

Nexa Settings is a global platform module with a small, typed interface. HTTP routes, Agent Runner pages, and future modules all use the same Registry, precedence resolver, validator, audit writer, and Feature Flag resolver.

```mermaid
flowchart LR
    UI[Settings UI / Module UI] --> API[/api/settings/v1]
    API --> Registry[Setting and Flag Registry]
    API --> Resolver[Scope and Precedence Resolver]
    Resolver --> DB[(settings / feature_flags)]
    API --> Audit[Audit Events]
    API --> Credentials[Credential Resource References]
    Registry --> Schema[Pydantic / JSON Schema]
```

A Setting Key is a stable machine identifier such as `agent_runner.review.default_language`. It is not user-entered and is not the UI label. The Registry supplies the label, description, type, default, scope, validation schema, restart requirement, and sensitivity.

## 2. Setting Registry

The Registry is code-defined in the first version. Administrators cannot create arbitrary keys through the API.

Each definition contains:

| Field | Purpose |
| --- | --- |
| `key` | Stable namespaced identifier |
| `namespace` | `platform` or `agent_runner` |
| `scope` | `global` or `workspace` |
| `value_type` | boolean, integer, string, enum, object, duration, resource reference |
| `default` | Code default used when no override exists |
| `schema` | Pydantic model or JSON Schema for validation |
| `sensitivity` | public, internal, secret-reference |
| `restart_required` | Whether a running process must reload |
| `audit` | Whether changes emit Audit Events |
| `menu` | Optional menu/feature binding |

Unknown keys are rejected. Schema changes increment `schema_version`; incompatible stored values must be migrated or explicitly reset before the new version is activated.

## 3. Scope classification

### Global settings

Global settings apply to the whole Nexa deployment:

- menu registration and visibility defaults;
- module/function master switches;
- Provider Catalog enablement;
- GitHub CLI runtime enablement, version policy, and auto-update policy;
- global default Review language;
- fixed Reviewer replica policy, Lease/heartbeat defaults, and retry defaults;
- audit retention defaults;
- installation and upgrade state.

### Workspace settings

Workspace settings apply to one Workspace:

- GitHub App binding and repository selection;
- Model Profiles and default Provider/Model;
- Prompt Template and Skill Bundle defaults;
- Review policy and default language;
- polling interval and enabled state;
- Worker Profile defaults and retry-policy overrides;
- Workspace-level feature switches.

Relationships that have their own resource, such as Provider Credentials, GitHub Installations, Model Profiles, Prompt versions, and Skill versions, are stored as foreign keys/resource references rather than duplicated inside generic Setting JSON.

## 4. Precedence and snapshots

```mermaid
flowchart TD
    Snapshot[Review Job Snapshot] --> Workspace[Workspace Override]
    Workspace --> Global[Global Override]
    Global --> Default[Registry Default]
```

Rules:

1. Review Jobs use an immutable snapshot of effective settings and resource versions.
2. Workspace overrides beat global overrides.
3. Deleting an override reveals the next level; it does not create a null value.
4. Global and Workspace values must validate against the same Registry schema.
5. A schema-incompatible stored value blocks resolution with a typed configuration error; the system does not silently fall back.
6. User-level generic Settings are out of scope for the first version. Per-user Provider Credentials are separate resources.

## 5. Feature Flags

Feature Flags use the independent `feature_flags` table and the Registry for known flag codes.

Resolution:

1. Review Job snapshots the resolved value when the flag affects execution.
2. Workspace row overrides global row.
3. If neither exists, use the Registry default.
4. Core Review defaults to false until Provider and GitHub setup is complete.
5. Menu visibility reads the effective flag but does not mutate it.

A Feature Flag controls whether a capability is available. A Setting controls how an available capability behaves.

## 6. Secret references

The database stores encrypted Secret ciphertext in dedicated Credential resources. Generic Settings never store Secret plaintext or ciphertext.

Allowed Setting value:

```json
{
  "provider_credential_id": "credential-uuid"
}
```

Credential creation uses a dedicated interface such as:

```http
POST /api/integrations/v1/provider-credentials
```

The response contains metadata only:

```json
{
  "id": "credential-uuid",
  "provider": "codex",
  "status": "active",
  "masked_hint": "sk-...abcd",
  "key_version": "2026-01"
}
```

The Credential interface owns encryption, validation, rotation, revocation, masking, and audit. Settings only resolves and snapshots the reference.

## 7. Deep module interface

The HTTP layer is an adapter over a small Settings module interface:

| Interface operation | Responsibility |
| --- | --- |
| `list_definitions()` | Return Registry metadata for the caller's allowed scopes |
| `resolve(scope, workspace_id, keys)` | Merge defaults/global/Workspace and validate |
| `update(scope, workspace_id, key, value, expected_version)` | Validate, optimistic-lock, persist, audit |
| `delete_override(scope, workspace_id, key, expected_version)` | Remove override and audit |
| `resolve_flag(code, workspace_id)` | Resolve Feature Flag precedence |
| `set_flag(code, workspace_id, enabled, reason, expected_version)` | Update flag and audit |
| `snapshot(workspace_id, keys)` | Produce immutable Review Job configuration |

Callers do not implement precedence, validation, masking, or audit themselves.

## 8. HTTP surface

All routes use `/api/settings/v1`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/definitions` | List Setting and Feature Flag definitions |
| `GET` | `/effective` | Read effective values with source metadata |
| `PATCH` | `/global/{key}` | Update a global Setting |
| `DELETE` | `/global/{key}` | Remove a global override |
| `PATCH` | `/workspaces/{workspace_id}/{key}` | Update a Workspace Setting |
| `DELETE` | `/workspaces/{workspace_id}/{key}` | Remove a Workspace override |
| `GET` | `/feature-flags` | List effective flags |
| `PATCH` | `/feature-flags/{code}` | Update global or Workspace flag |
| `GET` | `/me/tool-preferences/gh` | Read current User gh CLI preference |
| `PATCH` | `/me/tool-preferences/gh` | Update current User gh CLI preference |
| `DELETE` | `/me/tool-preferences/gh` | Reset current User preference to default |
| `POST` | `/snapshots` | Create a validated Review Job snapshot |

Read response shape:

```json
{
  "key": "agent_runner.review.default_language",
  "effective_value": "en",
  "source": "workspace",
  "schema_version": 1,
  "is_override": true,
  "etag": "\"7\""
}
```

Secret references are returned as IDs/status/masked hints only.

## 9. Optimistic concurrency

Every mutable Setting/Flag response returns an `ETag`. Updates require `If-Match`.

- Missing `If-Match`: `428 Precondition Required`.
- Stale ETag: `409 Conflict`.
- No mutation occurs on conflict.
- The client reloads effective state and retries explicitly.

Each successful update writes an Audit Event in the same transaction.

## 10. Error contract

Errors use RFC 9457 `application/problem+json`.

```json
{
  "type": "https://nexa.example/problems/invalid-setting",
  "title": "Invalid Setting value",
  "status": 400,
  "code": "setting.schema_violation",
  "detail": "default_language must be one of en, zh, ko.",
  "errors": [
    {"field": "value", "code": "invalid_enum", "message": "Unsupported language"}
  ]
}
```

| Status | Code family | Meaning |
| --- | --- | --- |
| 400 | `setting.*`, `feature_flag.*` | Unknown key or Schema violation |
| 403 | `settings.forbidden` | Scope or role not allowed |
| 404 | `settings.not_found` | Workspace/resource not found |
| 409 | `settings.version_conflict` | ETag conflict |
| 428 | `settings.precondition_required` | Missing If-Match |
| 503 | `settings.unavailable` | Storage unavailable |

## 11. Authorization model

The first version has a single Bootstrap Owner, but the API enforces the future role boundary:

- Global Setting/Feature Flag: Owner only.
- Workspace Setting/Feature Flag: Owner or Admin.
- Member: read effective settings only.
- Provider Credential: owner User or Owner/Admin.
- Secret values are never returned by any Settings route.

## 12. Menu control

Menu structure is code-registered. The Registry binds each menu item to:

- module code;
- required capability/Feature Flag;
- global visibility default;
- optional Workspace override;
- route and display metadata.

The first version does not allow arbitrary menu JSON or database-created menu items. Settings controls `visible` and `enabled`; it does not become a dynamic page builder.

## 13. Initial key catalog

The Registry starts with a small catalog and grows through code changes.

| Key | Scope | Default | Purpose |
| --- | --- | --- | --- |
| `platform.ui.menu.agent_runner.visible` | global | false | Show Agent Runner before setup |
| `platform.feature.agent_runner.enabled` | global | false | Master capability switch |
| `integrations.gh_cli.enabled` | global | true | Enable managed gh CLI runtime |
| `integrations.gh_cli.auto_update` | global | false | Allow automatic patch updates |
| `agent_runner.review.default_language` | global | en | Default Review language |
| `agent_runner.worker.reviewer_replicas` | global | 2 | Fixed Reviewer Pod count; read-only in MVP Settings |
| `agent_runner.worker.heartbeat_interval_seconds` | global | 15 | Worker heartbeat interval |
| `agent_runner.worker.lease_ttl_seconds` | global | 60 | Task Lease TTL |
| `agent_runner.task.auto_retry_max` | global | 3 | Automatic transient retry budget |
| `platform.audit.retention_days` | global | 90 | Default audit retention |
| `agent_runner.review.default_language` | workspace | inherit | Workspace language override |
| `agent_runner.poll.enabled` | workspace | false | Enable CLI supplemental polling |
| `agent_runner.poll.interval_seconds` | workspace | 300 | Polling interval |
| `agent_runner.task.auto_retry_max` | workspace | inherit | Workspace retry-budget override |

Keys with relationships to Provider, Prompt, Skill, GitHub, or Model resources use typed resource endpoints and IDs rather than generic free-form JSON wherever possible.

## 14. Managed gh CLI runtime

The application can install and update gh CLI online through a managed Tool Runtime, not through arbitrary shell scripts. The binary pool is global, but each User has an independent `user_tool_preferences` row controlling enablement, preferred succeeded version, and auto-update. Request identity comes from authentication context, never from a client-supplied User ID.

### Installation flow

```mermaid
sequenceDiagram
    participant U as Admin
    participant S as Settings API
    participant I as Tool Install Service
    participant R as Official Release
    participant V as Tools PVC
    U->>S: Install or update gh CLI
    S->>I: version + policy check
    I->>R: HTTPS download official package
    I->>I: verify allowlist, checksum/signature, archive safety
    I->>V: write staging directory
    I->>V: atomic version activation
    I->>I: gh --version self-check
    I-->>S: active version or failure
    S-->>U: status + audit + rollback option
```

Rules:

- Only official GitHub CLI releases and approved versions are accepted.
- No custom URL, shell script, or arbitrary archive path is accepted.
- Download, verification, extraction, and activation run as non-root.
- Tools live under `/data/tools/gh/<version>` on the PVC.
- The Docker image keeps a preinstalled fallback binary.
- Startup prefers a verified tools-volume version; missing/corrupt volume falls back to the image and emits Audit.
- Manual install/update is the default. Auto-update is a global Feature Flag limited to approved patch versions.
- Failure keeps the previous active version and records a failed installation attempt.
- Settings provides status, logs, retry, and manual rollback.
- The exact Tool Installation table/API state machine is a separate Wayfinder ticket created by this resolution.

## 15. Audit requirements

The following emit Audit Events:

- Setting create/update/delete;
- Feature Flag changes;
- Credential create/rotate/revoke;
- GitHub installation bind/unbind;
- gh CLI install/update/rollback/failure;
- Worker capacity changes;
- Prompt/Skill publish/archive.

Audit payloads contain resource IDs, old/new non-secret values, actor, Workspace, and reason. Secret plaintext/ciphertext is never included.

## 16. Deliberate deferrals

- Exact Registry key catalog beyond the initial list.
- Credential crypto envelope and rotation workflow.
- GitHub App installation state machine.
- Prompt/Skill manifest details.
- Exact gh CLI Tool Installation DDL and API state machine.
- Full user authentication and role-management UI.

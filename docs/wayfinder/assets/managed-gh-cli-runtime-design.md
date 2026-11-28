# Managed gh CLI Runtime and User Preference Design

Status: proposed Wayfinder resolution asset
Scope: shared gh CLI binary pool, per-user enablement, installation state machine, API, verification, logging, update, rollback, and PVC layout

## 1. Domain split

The managed gh CLI capability has two separate domain concepts:

- **Managed Tool Runtime**: one global, verified binary pool shared by the deployment.
- **User Tool Preference**: each User's independent choice to use the runtime, select a preferred installed version, and enable automatic updates.

A User disabling gh CLI does not uninstall the binary or affect other Users. The first version does not create per-user physical installations.

```mermaid
flowchart LR
    Admin[Owner / Admin] --> Runtime[Global Tool Runtime]
    Runtime --> Install[Tool Installations]
    User[Authenticated User] --> Preference[User Tool Preference]
    Preference --> Resolve[Resolve executable for request]
    Runtime --> Resolve
    Resolve --> GH[gh CLI process]
```

## 2. Request identity rule

Every request that uses a user-specific tool preference resolves the User from the authenticated server-side session or service identity.

- The client does not provide an arbitrary `user_id` for preference reads/writes.
- Administrative APIs may target another User only through explicit Owner/Admin authorization and audit.
- Review Jobs snapshot the effective User Tool Preference and active Tool Installation used for execution.

## 3. PostgreSQL records

### `integrations.tool_runtimes`

One row per managed tool.

| Column | Type | Notes |
| --- | --- | --- |
| `tool_code` | `text` PK | `gh` |
| `status` | `text` | CHECK: `image_fallback`, `active`, `updating`, `degraded` |
| `active_installation_id` | `uuid` FK → `tool_installations.id` | Null when using image fallback |
| `image_fallback_version` | `text` | Version preinstalled in the image |
| `auto_opt_in` | `boolean` | Default preference for new Users |
| `auto_update_enabled` | `boolean` | Global policy switch |
| `created_at`, `updated_at` | `timestamptz` | |

### `integrations.tool_installations`

One row per install, update, or rollback attempt.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `tool_code` | `text` FK → `tool_runtimes.tool_code` | |
| `version` | `text` | Semver |
| `operation` | `text` | CHECK: `install`, `update`, `rollback` |
| `status` | `text` | CHECK: `queued`, `running`, `succeeded`, `failed` |
| `phase` | `text` | CHECK: `download`, `verify`, `extract`, `activate`, `self_check` |
| `source` | `text` | Approved official release URL |
| `checksum` | `text` | Verified package checksum |
| `requested_by` | `uuid` FK → `users.id` | Owner/Admin |
| `error_code`, `error_message` | `text` | Sanitized failure details |
| `queued_at`, `started_at`, `finished_at` | `timestamptz` | |
| `created_at`, `updated_at` | `timestamptz` | |

Partial unique index: at most one `queued/running` Installation per `tool_code`.

### `integrations.tool_installation_events`

Append-only phase log.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `installation_id` | `uuid` FK → `tool_installations.id` | `ON DELETE CASCADE` |
| `sequence` | `integer` | Monotonic per Installation |
| `level` | `text` | CHECK: `info`, `warning`, `error` |
| `code` | `text` | Stable event code |
| `message` | `text` | Sanitized human-readable message |
| `metadata` | `jsonb` | No Secret/header/token |
| `created_at` | `timestamptz` | |

Unique: `(installation_id, sequence)`.

### `integrations.user_tool_preferences`

One row per User and managed tool.

| Column | Type | Notes |
| --- | --- | --- |
| `user_id` | `uuid` FK → `users.id` | Composite PK |
| `tool_code` | `text` FK → `tool_runtimes.tool_code` | Composite PK |
| `enabled` | `boolean` | Default false unless global auto-opt-in applies |
| `preferred_installation_id` | `uuid` FK → `tool_installations.id` | Nullable; must be a succeeded Installation for the same tool |
| `auto_update` | `boolean` | User choice, subject to global policy |
| `created_at`, `updated_at` | `timestamptz` | |

CHECK: a preferred Installation must exist, succeeded, and match `tool_code`. This can be enforced by a composite FK to a partial unique index on succeeded Installations or by a validation trigger if the database design requires stricter cross-row enforcement.

## 4. State machines

### Installation

```mermaid
stateDiagram-v2
    [*] --> queued: admin request
    queued --> running: worker claim
    running --> succeeded: verified and active
    running --> failed: download / verify / extract / self-check error
    failed --> queued: retry
    succeeded --> queued: rollback creates new operation
```

`phase` identifies the current step while status is `running`.

### Runtime

```mermaid
stateDiagram-v2
    [*] --> image_fallback: no verified volume version
    image_fallback --> updating: install starts
    active --> updating: install starts
    updating --> active: activation and self-check succeed
    updating --> degraded: activation fails
    degraded --> active: rollback succeeds
    degraded --> image_fallback: no usable volume version
```

The previous active version remains usable until the new version passes self-check.

## 5. API surface

### Global administration

| Method | Path | Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/settings/v1/tools` | Owner/Admin | List runtimes and active versions |
| `GET` | `/api/settings/v1/tools/gh` | Owner/Admin | Runtime status and fallback |
| `GET` | `/api/settings/v1/tools/gh/versions` | Owner/Admin | Installation history |
| `POST` | `/api/settings/v1/tools/gh/installations` | Owner/Admin | Install or update to an approved version |
| `POST` | `/api/settings/v1/tools/gh/installations/{id}/retry` | Owner/Admin | Retry a failed Installation |
| `POST` | `/api/settings/v1/tools/gh/installations/{id}/rollback` | Owner/Admin | Create rollback operation |
| `GET` | `/api/settings/v1/tools/gh/installations/{id}/events` | Owner/Admin | Read sanitized phase log |

Install request:

```json
{
  "version": "2.83.1",
  "operation": "update",
  "reason": "Approved patch update"
}
```

The server resolves the official release source; the client cannot provide an arbitrary URL.

### Current-user preference

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/settings/v1/me/tool-preferences/gh` | Read current User preference |
| `PATCH` | `/api/settings/v1/me/tool-preferences/gh` | Update current User preference |
| `DELETE` | `/api/settings/v1/me/tool-preferences/gh` | Reset to global default |

Preference response:

```json
{
  "tool_code": "gh",
  "enabled": false,
  "preferred_version": null,
  "auto_update": false,
  "effective_version": null,
  "source": "user"
}
```

The User identity comes from authentication context, not request JSON.

## 6. Resolution rules

For a request that needs gh CLI:

1. Load the authenticated User's preference.
2. If disabled, return a typed `tool.disabled_for_user` error.
3. If a preferred succeeded Installation exists and is still available, use it.
4. Otherwise use the Runtime's active Installation.
5. If no usable volume version exists, use the verified image fallback.
6. Snapshot the chosen Installation/version into the Review Job or operation record.

If a preferred version is removed by retention cleanup, the preference is reset to active version and an Audit Event is emitted.

## 7. Authorization

- Owner/Admin: global install, update, retry, rollback, retention cleanup, and global policy.
- User: own preference only.
- Member: may use gh CLI when own preference is enabled and capability policy permits.
- No user can provide arbitrary download URLs, commands, or scripts.

## 8. Installation workflow

```mermaid
sequenceDiagram
    participant A as Owner/Admin
    participant API as Settings API
    participant DB as PostgreSQL
    participant S as Tool Install Service
    participant R as Official Release
    participant V as Tools PVC
    A->>API: install/update approved version
    API->>DB: create queued Installation
    API-->>A: 202 + installation id
    API->>S: execute queued Installation
    S->>R: HTTPS download
    S->>S: verify version, checksum/signature, archive safety
    S->>V: write staging version
    S->>V: atomic current symlink switch
    S->>S: gh --version self-check
    S->>DB: succeeded + events + active version
    S-->>API: final status
```

The first version may execute this synchronously in a background thread started by the API process. It does not require a distributed job system.

## 9. Verification and security

- Official GitHub CLI releases only.
- Approved version allowlist; no arbitrary URL.
- HTTPS and published checksum/signature verification.
- Archive extraction rejects absolute paths, `..`, links escaping the staging root, and unexpected executables/scripts.
- Non-root extraction and execution.
- Binary permissions are owner-executable and not world-writable.
- Activation is an atomic symlink or directory rename on the same filesystem.
- Self-check runs only `gh --version` and a minimal help command.
- Authentication is checked separately by GitHub Connection resources.

## 10. Concurrency

- A partial unique index allows only one `queued/running` Installation per tool.
- Manual install/update/rollback and auto-update share the same claim path.
- A second concurrent request returns `409 tool.installation_in_progress`.
- No distributed lock, heartbeat, or lease is introduced in the single-Pod MVP.

## 11. Auto-update

- Global policy must allow auto-update.
- The User preference must enable it.
- Only approved patch versions are eligible.
- Auto-update creates a normal Installation record with `requested_by = system`.
- Failure leaves the current version active and emits Audit.
- Auto-update never runs concurrently with manual Installation operations.

## 12. Retention and cleanup

- Keep active version plus the two most recent succeeded versions.
- Keep failed Installation metadata and events for 90 days by default.
- Never auto-delete the active version or a version referenced by a User preference.
- Cleanup emits Audit and resets stale preferences to active version.

## 13. Rollback and image fallback

Rollback creates a new Installation with `operation = rollback`, targeting a previous succeeded version. It performs the same verification and self-check before activation.

PVC layout:

```text
/data/tools/gh/
  versions/
    2.82.1/bin/gh
    2.83.1/bin/gh
  current -> versions/2.83.1
```

Startup resolution:

1. Prefer the verified PVC active version.
2. If missing/corrupt, mark Runtime `degraded` or `image_fallback`.
3. Use the image-preinstalled gh CLI without interrupting service.
4. Emit Audit with reason and recovery action.

## 14. Deliberate deferrals

- Per-user physical gh CLI installations.
- Arbitrary third-party tool marketplaces.
- Custom download URLs or install scripts.
- Multi-Pod distributed installation coordination.
- Full GitHub authentication management; that belongs to GitHub Connection/App design.

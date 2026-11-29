# Nexa PostgreSQL Schema Design

Status: proposed Wayfinder resolution asset
Scope: `ai_factory` PostgreSQL greenfield schema and Alembic baseline

## 1. Design principles

- PostgreSQL is the canonical server database; SQLite is only a Demo/offline adapter.
- Use PostgreSQL-native types and constraints: `uuid`, `timestamptz`, JSONB, ENUM, foreign keys, CHECK constraints, partial indexes, composite indexes, and GIN indexes.
- Keep stable relational facts in columns; use JSONB for snapshots, extension metadata, page snapshots, and redacted audit diffs.
- Every business row is Workspace-scoped, directly or through an aggregate root.
- Published Prompt/Skill versions and Review Job configuration snapshots are immutable.
- Reviewer Pods are persisted as Worker instances; Worker Profiles remain configuration entities.
- Secret values never appear in domain rows; only ciphertext, key version, and metadata are stored.
- The first release uses two fixed Reviewer Pods with PostgreSQL Task Leases; no HPA or nested containers are introduced.

## 2. Schema namespaces

| Schema | Purpose |
| --- | --- |
| `platform` | Users, Workspaces, Membership, Settings, Feature Flags, Audit |
| `integrations` | Provider catalog/credentials, GitHub App/webhook state, and Worker instances |
| `agent_runner` | Repositories, Review Plans/Jobs/Tasks, raw/final Findings, Synthesis, Prompt/Skill versions, Worker profiles, queue and polling state |

Alembic owns the `alembic_version` table in its configured schema. `nexa_migrator` owns database objects; `nexa_runtime` receives DML/sequence privileges only; `nexa_audit_retention` receives bounded delete access to `platform.audit_events`. Application roles never own schemas or execute DDL.

## 3. PostgreSQL ENUM types

| Enum | Values |
| --- | --- |
| `platform.workspace_role` | `owner`, `admin`, `member` |
| `platform.user_status` | `active`, `disabled` |
| `platform.workspace_status` | `active`, `archived` |
| `platform.setting_scope` | `global`, `workspace` |
| `platform.actor_type` | `user`, `service`, `system` |
| `platform.audit_security_class` | `standard`, `security` |
| `integrations.credential_status` | `active`, `decrypt_only`, `retired`, `revoked`, `expired` |
| `integrations.github_installation_status` | `pending`, `active`, `suspended`, `deleted`, `error` |
| `integrations.github_access_mode` | `github_app`, `service_account_pat`, `read_only` |
| `integrations.github_connection_status` | `active`, `disabled`, `error` |
| `agent_runner.review_mode` | `standard`, `custom` |
| `agent_runner.review_source` | `api`, `github_webhook`, `github_poll` |
| `agent_runner.review_job_status` | `queued`, `running`, `aggregating`, `completed`, `failed`, `partial_failed` |
| `agent_runner.review_task_status` | `queued`, `running`, `completed`, `failed` |
| `agent_runner.synthesis_status` | `not_started`, `running`, `succeeded`, `failed`, `manual` |
| `agent_runner.review_status` | `awaiting_review`, `approved`, `changes_requested`, `published`, `partial_failed` |
| `agent_runner.finding_severity` | `p0`, `p1`, `p2`, `p3` |
| `agent_runner.finding_side` | `left`, `right` |
| `agent_runner.finding_status` | `pending`, `approved`, `rejected`, `changes_requested`, `publishing`, `published`, `failed` |
| `agent_runner.version_status` | `draft`, `published`, `archived` |
| `agent_runner.skill_source_type` | `git`, `local` |
| `agent_runner.attempt_status` | `running`, `succeeded`, `failed` |
| `agent_runner.error_class` | `transient`, `permanent` |

Provider codes are not ENUMs. `integrations.provider_catalog` is an extensible reference table seeded with `qoder` and `codex`.

## 4. Platform relationships

```mermaid
erDiagram
    users ||--o{ user_identities : has
    workspaces ||--o{ workspace_memberships : contains
    users ||--o{ workspace_memberships : joins
    workspaces ||--o{ settings : configures
    workspaces ||--o{ feature_flags : controls
    users ||--o{ audit_events : performs
    workspaces ||--o{ audit_events : scopes
```

### `platform.users`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Application-generated UUIDv7 |
| `email` | `text` | Case-insensitive unique index on `lower(email)` |
| `display_name` | `text` | Not null |
| `status` | `platform.user_status` | Default `active` |
| `created_at`, `updated_at` | `timestamptz` | UTC |
| `deleted_at` | `timestamptz` | Nullable soft delete |

### `platform.user_identities`

Reserved for future password/OIDC identities without implementing the user system now.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `user_id` | `uuid` FK → `users.id` | `ON DELETE RESTRICT` |
| `provider` | `text` | For example `local`, `oidc` |
| `subject` | `text` | Provider subject |
| `metadata` | `jsonb` | Non-secret identity metadata |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(provider, subject)`.

### `platform.workspaces`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `slug` | `text` | Unique, URL-safe |
| `name` | `text` | |
| `status` | `platform.workspace_status` | Default `active` |
| `created_at`, `updated_at` | `timestamptz` | |
| `deleted_at` | `timestamptz` | |

### `platform.workspace_memberships`

| Column | Type | Notes |
| --- | --- | --- |
| `workspace_id` | `uuid` FK → `workspaces.id` | Composite PK |
| `user_id` | `uuid` FK → `users.id` | Composite PK |
| `role` | `platform.workspace_role` | |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(workspace_id, user_id)`.

### `platform.settings`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `scope` | `platform.setting_scope` | |
| `workspace_id` | `uuid` FK → `workspaces.id` | Null only for global scope |
| `key` | `text` | Stable machine key |
| `value` | `jsonb` | Typed by `schema_version` |
| `schema_version` | `integer` | Default 1 |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | Nullable for system actions |
| `created_at`, `updated_at` | `timestamptz` | |

CHECK: global scope has null `workspace_id`; Workspace scope has non-null `workspace_id`.

Partial unique indexes:

- global: `(key)` where `scope = 'global'`;
- Workspace: `(workspace_id, key)` where `scope = 'workspace'`.

### `platform.feature_flags`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `scope` | `platform.setting_scope` | |
| `workspace_id` | `uuid` FK → `workspaces.id` | Null only for global scope |
| `code` | `text` | Stable feature code |
| `enabled` | `boolean` | |
| `reason` | `text` | Operator-visible reason |
| `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at` | `timestamptz` | |

Partial unique indexes mirror `settings`.

### `platform.audit_events`

Append-only.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | UUIDv7 |
| `workspace_id` | `uuid` FK → `workspaces.id` | Nullable for global events |
| `actor_type` | `platform.actor_type` | user/service/system |
| `actor_user_id` | `uuid` FK → `users.id` | Nullable for system/service |
| `auth_method` | `text` | session, api_key, github_app, system |
| `request_id` | `text` | Correlation ID |
| `source_ip`, `user_agent` | `text` | Optional and privacy-controlled |
| `action` | `text` | Stable `<domain>.<entity>.<action>` code |
| `target_type`, `target_id` | `text` | Target identity |
| `before`, `after` | `jsonb` | Redacted changed fields only |
| `metadata` | `jsonb` | Sanitized context |
| `security_class` | `platform.audit_security_class` | standard/security |
| `created_at` | `timestamptz` | |

Indexes:

- `(workspace_id, created_at desc, id desc)`;
- `(actor_user_id, created_at desc)`;
- `(action, created_at desc)`;
- `(target_type, target_id, created_at desc)`;
- partial security index where `security_class = 'security'`.

The application role has INSERT/SELECT only. A dedicated retention role performs batched deletes and writes a cleanup Audit Event.

## 5. Integration relationships

```mermaid
erDiagram
    provider_catalog ||--o{ provider_credentials : supports
    users ||--o{ provider_credentials : owns
    github_enterprise_instances ||--o{ github_app_config : configures
    github_app_config ||--o{ github_installations : registers
    github_enterprise_instances ||--o{ github_installations : hosts
    github_installations ||--o{ workspace_github_installations : serves
    workspaces ||--o{ workspace_github_installations : binds
    github_installations ||--o{ github_webhook_events : emits
    workspaces ||--o{ github_service_account_connections : owns
    github_enterprise_instances ||--o{ github_service_account_connections : hosts
    github_service_account_connections ||--o{ github_sync_runs : records
    github_installations ||--o{ github_sync_runs : records
    agent_runner.repositories }o--o| github_installations : accesses
    agent_runner.repositories }o--o| github_service_account_connections : accesses
    tool_runtimes ||--o{ tool_installations : records
    tool_installations ||--o{ tool_installation_events : logs
    users ||--o{ user_tool_preferences : chooses
    tool_runtimes ||--o{ user_tool_preferences : offers
    tool_installations ||--o{ user_tool_preferences : prefers
```

### `integrations.provider_catalog`

| Column | Type | Notes |
| --- | --- | --- |
| `code` | `text` PK | `qoder`, `codex`, future providers |
| `display_name` | `text` | |
| `capabilities` | `jsonb` | Structured output, skills, tools, auth modes |
| `enabled` | `boolean` | Global catalog switch |
| `created_at`, `updated_at` | `timestamptz` | |

### `integrations.provider_credentials`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Stable credential identity |
| `user_id` | `uuid` FK → `users.id` | Credential owner |
| `provider_code` | `text` FK → `provider_catalog.code` | |
| `version` | `integer` | Monotonic per User/Provider |
| `ciphertext`, `nonce`, `wrapped_dek` | `bytea` | AES-GCM envelope components |
| `kek_ref`, `kek_version`, `kek_material_id` | `text` | Immutable KEK metadata |
| `aead`, `format_version`, `dek_id` | `text`, `smallint`, `uuid` | Cryptographic format identity |
| `metadata` | `jsonb` | Non-secret auth mode, expiry, masked hint |
| `status` | `integrations.credential_status` | |
| `created_at`, `updated_at`, `expires_at`, `revoked_at`, `rotated_at`, `last_used_at` | `timestamptz` | |
| `deleted_at` | `timestamptz` | |

Partial unique index: one `active` credential per `(user_id, provider_code)`. Unique: `(user_id, provider_code, version)`.

The exact AEAD envelope format is implemented by the Provider Credential module; the schema stores only ciphertext and cryptographic metadata.

### `integrations.credential_key_registry`

| Column | Type | Notes |
| --- | --- | --- |
| `kek_ref` | `text` PK | Immutable key reference |
| `kek_version` | `text` | Composite PK |
| `status` | `text` | CHECK: `active`, `decrypt_only`, `retired` |
| `backup_reference` | `text` | Protected backup/escrow reference |
| `created_at`, `retired_at` | `timestamptz` | |

No plaintext KEK or DEK is stored.

### `integrations.github_enterprise_instances`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `host` | `text` | Unique GHES hostname |
| `display_name` | `text` | |
| `enabled` | `boolean` | |
| `created_at`, `updated_at` | `timestamptz` | |

The first version enables one row. Public `github.com` is not a supported target.

### `integrations.github_app_config`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `client_id` | `text` | GitHub App client ID |
| `private_key_secret_ref` | `text` | Deployment Secret reference |
| `webhook_secret_ref` | `text` | Deployment Secret reference |
| `permissions`, `events` | `jsonb` | App registration snapshot |
| `enabled` | `boolean` | |
| `created_at`, `updated_at` | `timestamptz` | |

Private key and webhook secret values are never stored in PostgreSQL.

### `integrations.github_installations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `app_config_id` | `uuid` FK → `github_app_config.id` | |
| `github_installation_id` | `bigint` | Unique within enterprise instance |
| `account_login` | `text` | User or organization login |
| `account_type` | `text` | `user` or `organization` |
| `status` | `integrations.github_installation_status` | |
| `permissions` | `jsonb` | Installed permission snapshot |
| `token_ciphertext`, `token_key_version`, `token_expires_at` | `bytea`, `text`, `timestamptz` | Encrypted short-lived IAT cache |
| `last_sync_at`, `last_error_code`, `last_error`, `failure_count` | `timestamptz`, `text`, `text`, `integer` | Sanitized health |
| `created_at`, `updated_at`, `suspended_at`, `deleted_at` | `timestamptz` | |

Unique: `(enterprise_instance_id, github_installation_id)`.

### `integrations.workspace_github_installations`

| Column | Type | Notes |
| --- | --- | --- |
| `workspace_id` | `uuid` FK → `workspaces.id` | Composite PK |
| `installation_id` | `uuid` FK → `github_installations.id` | Composite PK |
| `is_primary` | `boolean` | Default true |
| `status` | `integrations.github_connection_status` | Default active |
| `last_sync_at`, `last_error_code`, `last_error` | `timestamptz`, `text`, `text` | Sanitized health |
| `created_at`, `updated_at` | `timestamptz` | |

Partial unique index: one primary Installation per Workspace.

### `integrations.github_service_account_connections`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `access_mode` | `integrations.github_access_mode` | `service_account_pat` or `read_only` |
| `token_secret_ref` | `text` | Secret reference, never plaintext |
| `status` | `integrations.github_connection_status` | |
| `created_by` | `uuid` FK → `users.id` | |
| `last_validated_at`, `last_error_code`, `last_error` | `timestamptz`, `text`, `text` | Sanitized health |
| `created_at`, `updated_at`, `revoked_at` | `timestamptz` | |

Partial unique index: one active Service Account Connection per Workspace and enterprise instance.

### `integrations.github_sync_runs`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `installation_id` | `uuid` FK → `github_installations.id` | Nullable in PAT mode |
| `service_account_connection_id` | `uuid` FK → `github_service_account_connections.id` | Nullable in App mode |
| `trigger` | `text` | CHECK: `manual`, `scheduled`, `recovery` |
| `status` | `text` | CHECK: `queued`, `running`, `succeeded`, `failed` |
| `stats` | `jsonb` | Repositories, PRs, jobs, ignored counts |
| `error_code`, `error` | `text` | Sanitized failure |
| `started_at`, `finished_at`, `created_at` | `timestamptz` | |

CHECK: exactly one of Installation or Service Account Connection is set.

### `integrations.github_webhook_events`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `delivery_id` | `text` | Unique GitHub delivery ID |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `installation_id` | `uuid` FK → `github_installations.id` | Nullable for non-installation events |
| `event_type`, `action` | `text` | |
| `repository_id` | `uuid` FK → `agent_runner.repositories.id` | Nullable until resolved |
| `head_sha` | `text` | Nullable PR Head SHA |
| `payload` | `jsonb` | Original event payload |
| `received_at`, `processed_at` | `timestamptz` | |
| `status` | `text` | CHECK: `received`, `processed`, `ignored`, `failed` |
| `error` | `text` | |

Unique: `delivery_id`. Index: `(status, received_at)`.

### `integrations.tool_runtimes`

| Column | Type | Notes |
| --- | --- | --- |
| `tool_code` | `text` PK | `gh` |
| `status` | `text` | CHECK: `image_fallback`, `active`, `updating`, `degraded` |
| `active_installation_id` | `uuid` FK → `tool_installations.id` | Null for image fallback |
| `image_fallback_version` | `text` | Preinstalled image version |
| `auto_opt_in` | `boolean` | Default for new User preferences |
| `auto_update_enabled` | `boolean` | Global policy |
| `created_at`, `updated_at` | `timestamptz` | |

### `integrations.tool_installations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `tool_code` | `text` FK → `tool_runtimes.tool_code` | |
| `version` | `text` | Semver |
| `operation` | `text` | CHECK: `install`, `update`, `rollback` |
| `status` | `text` | CHECK: `queued`, `running`, `succeeded`, `failed` |
| `phase` | `text` | CHECK: `download`, `verify`, `extract`, `activate`, `self_check` |
| `source`, `checksum` | `text` | Approved source and verified checksum |
| `requested_by` | `uuid` FK → `users.id` | Owner/Admin or system |
| `error_code`, `error_message` | `text` | Sanitized failure details |
| `queued_at`, `started_at`, `finished_at` | `timestamptz` | |
| `created_at`, `updated_at` | `timestamptz` | |

Partial unique index: one `queued/running` Installation per tool.

### `integrations.tool_installation_events`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `installation_id` | `uuid` FK → `tool_installations.id` | `ON DELETE CASCADE` |
| `sequence` | `integer` | Unique per Installation |
| `level` | `text` | CHECK: `info`, `warning`, `error` |
| `code`, `message` | `text` | Sanitized event details |
| `metadata` | `jsonb` | No Secret values |
| `created_at` | `timestamptz` | |

### `integrations.user_tool_preferences`

| Column | Type | Notes |
| --- | --- | --- |
| `user_id` | `uuid` FK → `users.id` | Composite PK |
| `tool_code` | `text` FK → `tool_runtimes.tool_code` | Composite PK |
| `enabled` | `boolean` | User choice |
| `preferred_installation_id` | `uuid` FK → `tool_installations.id` | Succeeded version only |
| `auto_update` | `boolean` | User choice subject to global policy |
| `created_at`, `updated_at` | `timestamptz` | |

User identity is always resolved from authentication context. Generic Settings do not store these preferences.

### `integrations.worker_instances`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Stable Worker identity |
| `pod_name` | `text` | Unique Kubernetes Pod name |
| `worker_profile_id` | `uuid` FK → `agent_runner.worker_profiles.id` | Nullable generic Worker |
| `image_version` | `text` | Deployed image tag/digest |
| `status` | `text` | CHECK: `starting`, `online`, `busy`, `draining`, `offline` |
| `current_task_id` | `uuid` FK → `agent_runner.review_tasks.id` | Nullable |
| `last_heartbeat_at` | `timestamptz` | |
| `started_at`, `stopped_at` | `timestamptz` | |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `pod_name`. Index: `(status, last_heartbeat_at)`.

## 6. Agent Runner relationships

```mermaid
erDiagram
    workspaces ||--o{ repositories : owns
    workspaces ||--o{ review_plans : configures
    review_plans ||--o{ review_plan_items : contains
    repositories ||--o{ review_jobs : reviews
    review_jobs ||--o{ review_tasks : contains
    review_tasks ||--o{ review_task_attempts : records
    review_tasks ||--o{ review_task_findings : produces
    issue_catalog ||--o{ review_task_findings : classifies
    issue_catalog ||--o{ findings : classifies
    review_jobs ||--o{ review_synthesis_runs : synthesizes
    review_synthesis_runs ||--o{ review_synthesis_decisions : records
    review_synthesis_runs ||--o{ findings : finalizes
    review_task_findings ||--o{ review_synthesis_decisions : decides
    findings ||--o{ review_synthesis_decisions : targets
    findings ||--o{ finding_sources : cites
    review_task_findings ||--o{ finding_sources : sources
    worker_instances ||--o{ review_task_attempts : executes
    users ||--o{ provider_credentials : owns
    provider_credentials ||--o{ review_tasks : snapshots
    workspaces ||--o{ model_profiles : configures
    model_profiles ||--o{ review_tasks : selects
    prompt_templates ||--o{ prompt_template_versions : versions
    prompt_template_versions ||--o{ review_tasks : snapshots
    skill_bundles ||--o{ skill_bundle_versions : versions
    skill_bundle_versions ||--o{ review_tasks : snapshots
    worker_profiles ||--o{ review_tasks : configures
    review_jobs ||--o{ findings : contains
    findings ||--o{ finding_publication_attempts : records
    review_jobs ||--o{ idempotency_keys : deduplicates
    repositories ||--o{ github_poll_state : polls
    repositories ||--o{ github_poll_pages : paginates
    repositories ||--o{ github_pr_state : tracks
```

### `agent_runner.repositories`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `enterprise_instance_id` | `uuid` FK → `github_enterprise_instances.id` | |
| `github_repo_id` | `bigint` | GitHub numeric ID |
| `owner`, `name`, `full_name` | `text` | `full_name` remains authoritative slug |
| `default_branch` | `text` | |
| `access_mode` | `integrations.github_access_mode` | |
| `installation_id` | `uuid` FK → `github_installations.id` | Nullable outside App mode |
| `service_account_connection_id` | `uuid` FK → `github_service_account_connections.id` | Nullable outside PAT mode |
| `enabled` | `boolean` | |
| `last_sync_at`, `last_error_code`, `last_error` | `timestamptz`, `text`, `text` | Sanitized health |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

CHECK: App mode requires only `installation_id`; PAT mode requires only `service_account_connection_id`; read-only mode may omit both.

Unique: `(workspace_id, github_repo_id)` and `(workspace_id, full_name)` excluding deleted rows.

### `agent_runner.model_profiles`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `provider_code` | `text` FK → `provider_catalog.code` | |
| `name` | `text` | |
| `model_id` | `text` | Provider model identifier |
| `parameters` | `jsonb` | Temperature, max turns, tool policy |
| `is_default` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Partial unique indexes: `(workspace_id, name)` and one default per `(workspace_id, provider_code)` excluding deleted rows.

### `agent_runner.prompt_templates`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `key`, `name`, `description` | `text` | |
| `enabled` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Unique: `(workspace_id, key)` excluding deleted rows.

### `agent_runner.prompt_template_versions`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `template_id` | `uuid` FK → `prompt_templates.id` | |
| `version` | `integer` | Positive |
| `status` | `agent_runner.version_status` | |
| `manifest` | `jsonb` | Canonical Prompt Template Manifest v1 |
| `checksum` | `text` | Canonical JCS SHA-256; `sha256:` prefix |
| `created_by` | `uuid` FK → `users.id` | |
| `created_at`, `published_at`, `archived_at` | `timestamptz` | |

Unique: `(template_id, version)`. Partial unique index: one published version per template.

Checks:

- `manifest ->> 'kind' = 'PromptTemplate'`;
- `manifest ->> 'schema_version' = '1'`;
- `manifest ->> 'version' = version::text`;
- `manifest ->> 'status' = status::text`;
- `checksum` matches `^sha256:[0-9a-f]{64}$`.

Published/archived versions are immutable. The Manifest is the only source for prompt content and variable declarations.

### `agent_runner.skill_bundles`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `key`, `name`, `description` | `text` | |
| `source_type` | `agent_runner.skill_source_type` | |
| `source_uri` | `text` | Git URL or local development path |
| `enabled` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Unique: `(workspace_id, key)` excluding deleted rows.

### `agent_runner.skill_bundle_versions`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `bundle_id` | `uuid` FK → `skill_bundles.id` | |
| `version` | `integer` | Positive |
| `status` | `agent_runner.version_status` | |
| `source_ref` | `text` | Commit SHA or local checksum |
| `manifest` | `jsonb` | Canonical Skill Bundle Manifest v1 |
| `checksum` | `text` | Canonical JCS SHA-256; `sha256:` prefix |
| `created_by` | `uuid` FK → `users.id` | |
| `created_at`, `published_at`, `archived_at` | `timestamptz` | |

Unique: `(bundle_id, version)`. Partial unique index: one published version per bundle.

Checks:

- `manifest ->> 'kind' = 'SkillBundle'`;
- `manifest ->> 'schema_version' = '1'`;
- `manifest ->> 'version' = version::text`;
- `manifest ->> 'status' = status::text`;
- `checksum` matches `^sha256:[0-9a-f]{64}$`.

Published/archived versions are immutable.

### `agent_runner.worker_profiles`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `name` | `text` | |
| `task_concurrency` | `smallint` | Default 1; CHECK = 1 in MVP |
| `default_model_profile_id` | `uuid` FK → `model_profiles.id` | |
| `default_prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | |
| `default_skill_version_id` | `uuid` FK → `skill_bundle_versions.id` | Nullable |
| `enabled` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Partial unique index: one enabled profile per Workspace. Reviewer Pod instances are stored in `integrations.worker_instances`.

### `agent_runner.review_plans`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `key`, `name`, `description` | `text` | |
| `enabled` | `boolean` | |
| `created_by`, `updated_by` | `uuid` FK → `users.id` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

Unique: `(workspace_id, key)` excluding deleted rows.

### `agent_runner.review_plan_items`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `plan_id` | `uuid` FK → `review_plans.id` | `ON DELETE CASCADE` |
| `role` | `text` | Specialized reviewer role |
| `required` | `boolean` | Default true |
| `order` | `integer` | Positive scheduling order |
| `worker_profile_id` | `uuid` FK → `worker_profiles.id` | |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | |
| `prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | Nullable |
| `skill_version_id` | `uuid` FK → `skill_bundle_versions.id` | Nullable |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(plan_id, role, model_profile_id)`.

### `agent_runner.issue_catalog`

| Column | Type | Notes |
| --- | --- | --- |
| `code` | `text` PK | Stable issue type |
| `display_name`, `description` | `text` | |
| `default_severity` | `agent_runner.finding_severity` | Optional guidance |
| `enabled` | `boolean` | |
| `created_at`, `updated_at` | `timestamptz` | |

### `agent_runner.review_jobs`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Preserve legacy UUID |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `repository_id` | `uuid` FK → `repositories.id` | |
| `pr_number` | `integer` | CHECK > 0 |
| `base_branch`, `head_sha` | `text` | SHA CHECK: 40 lowercase hex |
| `mode` | `agent_runner.review_mode` | |
| `custom_prompt` | `text` | Nullable |
| `source` | `agent_runner.review_source` | |
| `status` | `agent_runner.review_job_status` | Parent lifecycle |
| `review_status` | `agent_runner.review_status` | Human-review aggregate |
| `synthesis_status` | `agent_runner.synthesis_status` | Default `not_started` |
| `manual_synthesis` | `boolean` | Default false; true only for human fallback |
| `request_snapshot`, `config_snapshot` | `jsonb` | Immutable request and global policy snapshot |
| `result` | `jsonb` | Final structured review |
| `raw_output`, `summary`, `error` | `text` | Parent result/error |
| `queued_at`, `started_at`, `finished_at` | `timestamptz` | |
| `request_changes_review_id` | `bigint` | GitHub Review ID |
| `request_changes_review_url` | `text` | |
| `request_changes_review_event` | `text` | CHECK: `REQUEST_CHANGES`, `COMMENT` |
| `request_changes_review_fallback` | `text` | Nullable reason code |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(repository_id, pr_number, head_sha)`.

Indexes:

- `(workspace_id, status, created_at desc)`;
- `(repository_id, pr_number, created_at desc)`;
- `(synthesis_status, created_at desc)`.

Legacy SQLite `comment_status`, `comment_error`, and `comment_url` fields are not part of the greenfield PostgreSQL model.

### `agent_runner.review_tasks`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `plan_item_id` | `uuid` FK → `review_plan_items.id` | Snapshot source; RESTRICT on hard delete |
| `role` | `text` | For example `security`, `correctness`, `tests` |
| `required` | `boolean` | Default true |
| `order` | `integer` | Snapshot scheduling order |
| `worker_profile_id` | `uuid` FK → `worker_profiles.id` | |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | Snapshot reference |
| `provider_code` | `text` FK → `provider_catalog.code` | Snapshot |
| `provider_credential_id` | `uuid` FK → `provider_credentials.id` | No Secret |
| `credential_version` | `integer` | Exact credential generation |
| `credential_kek_version` | `text` | Decryption routing metadata |
| `credential_status_snapshot` | `integrations.credential_status` | Status at Task creation |
| `credential_owner_user_id` | `uuid` FK → `users.id` | Snapshot owner |
| `prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | Nullable for custom-only run |
| `skill_version_id` | `uuid` FK → `skill_bundle_versions.id` | Nullable |
| `prompt_snapshot` | `jsonb` | Immutable manifest, resolved variables, rendered hash, and checksum |
| `skill_snapshot` | `jsonb` | Immutable manifest, selected Provider adaptation, and checksum |
| `prompt_checksum`, `skill_checksum` | `text` | Verified published-content hashes |
| `config_snapshot` | `jsonb` | Immutable Provider/tool/policy runtime config |
| `status` | `agent_runner.review_task_status` | |
| `attempt_count` | `integer` | Default 0 |
| `auto_retry_remaining` | `smallint` | Default 3; human retry resets to 3 |
| `next_attempt_at` | `timestamptz` | Nullable retry time |
| `last_error_class` | `agent_runner.error_class` | Nullable |
| `last_error` | `text` | Sanitized |
| `worker_id` | `uuid` FK → `worker_instances.id` | Nullable |
| `lease_expires_at` | `timestamptz` | Nullable |
| `result`, `raw_output`, `summary`, `error` | `jsonb`, `text`, `text`, `text` | Task result |
| `queued_at`, `started_at`, `finished_at` | `timestamptz` | |
| `created_at`, `updated_at` | `timestamptz` | |

Unique: `(job_id, role, model_profile_id)`.

Checks:

- A non-null `prompt_version_id` requires non-null `prompt_snapshot` and `prompt_checksum`; a null version requires null snapshot/checksum.
- A non-null `skill_version_id` requires non-null `skill_snapshot` and `skill_checksum`; a null version requires null snapshot/checksum.
- Snapshot checksums match `^sha256:[0-9a-f]{64}$`.
- Snapshot manifests and selected Provider adaptation are immutable after Task creation.

Indexes:

- partial queue index on `(required DESC, order, next_attempt_at NULLS FIRST, queued_at, id)` where `status = 'queued'`;
- partial lease index on `(lease_expires_at)` where `status = 'running'`;
- `(job_id, status, role)`;
- `(worker_id, status)`.

### `agent_runner.review_task_attempts`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `task_id` | `uuid` FK → `review_tasks.id` | `ON DELETE CASCADE` |
| `attempt_number` | `integer` | |
| `worker_id` | `uuid` FK → `worker_instances.id` | |
| `worker_profile_id` | `uuid` FK → `worker_profiles.id` | |
| `status` | `agent_runner.attempt_status` | |
| `error_class` | `agent_runner.error_class` | Nullable |
| `started_at`, `finished_at` | `timestamptz` | |
| `error` | `text` | |
| `created_at` | `timestamptz` | |

Unique: `(task_id, attempt_number)`.

### `agent_runner.review_task_findings`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `task_id` | `uuid` FK → `review_tasks.id` | `ON DELETE CASCADE` |
| `severity` | `agent_runner.finding_severity` | |
| `issue_type` | `text` | Controlled taxonomy |
| `title`, `path` | `text` | |
| `line` | `integer` | CHECK > 0 |
| `side` | `agent_runner.finding_side` | |
| `body`, `suggestion` | `text` | Model output |
| `translations` | `jsonb` | Optional zh/ko |
| `fingerprint` | `text` | Normalized dedupe key |
| `possible_duplicate` | `boolean` | Default false |
| `created_at` | `timestamptz` | |

Indexes: `(task_id, severity, issue_type)`, `(fingerprint)`, GIN on `translations`.

### `agent_runner.review_synthesis_runs`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `attempt_number` | `integer` | Unique within Job; default 1 |
| `provider_code` | `text` FK → `provider_catalog.code` | Strong model Provider |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | |
| `provider_credential_id` | `uuid` FK → `provider_credentials.id` | No Secret |
| `credential_version` | `integer` | Exact credential generation |
| `credential_kek_version` | `text` | Decryption routing metadata |
| `credential_status_snapshot` | `integrations.credential_status` | Status at Run creation |
| `credential_owner_user_id` | `uuid` FK → `users.id` | |
| `prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | Pinned strong-model Prompt |
| `contract_version` | `integer` | Input/output contract version |
| `status` | `agent_runner.synthesis_status` | `running`, `succeeded`, or `failed` |
| `input_snapshot`, `output` | `jsonb` | Immutable input and validated output |
| `input_hash`, `output_hash` | `text` | SHA-256 of canonical contract payloads |
| `validation_result` | `jsonb` | Structured validation errors or success |
| `provider_retry_count`, `repair_count` | `smallint` | Bounded retry accounting |
| `usage`, `raw_output`, `error` | `jsonb`, `text`, `text` | Token usage when available; sanitized diagnostics |
| `duration_ms` | `integer` | Observed execution duration |
| `started_at`, `finished_at`, `created_at` | `timestamptz` | |

Unique: `(job_id, attempt_number)`.

Indexes:

- `(job_id, attempt_number desc)`;
- partial unique on `(job_id)` where `status = 'running'`;
- `(provider_code, created_at desc)`.

### `agent_runner.review_synthesis_decisions`

| Column | Type | Notes |
| --- | --- | --- |
| `run_id` | `uuid` FK → `review_synthesis_runs.id` | Composite PK, cascade |
| `task_finding_id` | `uuid` FK → `review_task_findings.id` | Composite PK, cascade |
| `decision` | `text` | CHECK: `accepted`, `merged`, `rewritten`, `rejected`, `needs_human_review` |
| `target_final_id` | `uuid` FK → `findings.id` | Nullable only for `rejected`; `ON DELETE RESTRICT` |
| `cluster_id` | `uuid` | Input conflict cluster |
| `rationale` | `text` | Required strong-model explanation |
| `metadata` | `jsonb` | Sanitized severity-change and cross-cluster context |

CHECK: `target_final_id IS NOT NULL` unless `decision = 'rejected'`.

Indexes: `(target_final_id)`, `(run_id, decision)`.

### `agent_runner.finding_sources`

| Column | Type | Notes |
| --- | --- | --- |
| `finding_id` | `uuid` FK → `findings.id` | Composite PK, cascade |
| `task_finding_id` | `uuid` FK → `review_task_findings.id` | Composite PK, cascade |
| `decision` | `text` | CHECK: `accepted`, `merged`, `rewritten`, `needs_human_review`; rejected decisions live on the Synthesis Run |
| `metadata` | `jsonb` | Sanitized lineage/conflict context |

### `agent_runner.findings`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Preserve legacy UUID |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `synthesis_run_id` | `uuid` FK → `review_synthesis_runs.id` | Nullable for manual fallback |
| `source_type` | `text` | CHECK: `task`, `synthesis`, `manual` |
| `confidence` | `numeric(4,3)` | CHECK between 0 and 1 |
| `needs_human_review` | `boolean` | Default false; required true for new Synthesis findings |
| `evidence` | `jsonb` | Source excerpt references and explanations |
| `severity` | `agent_runner.finding_severity` | |
| `issue_type` | `text` | Controlled taxonomy |
| `fingerprint` | `text` | Final dedupe key |
| `title`, `path` | `text` | |
| `line` | `integer` | CHECK > 0 |
| `side` | `agent_runner.finding_side` | |
| `body`, `suggestion` | `text` | English source |
| `translations` | `jsonb` | `zh` and `ko` objects |
| `status` | `agent_runner.finding_status` | |
| `reviewer_note` | `text` | |
| `github_comment_id` | `bigint` | |
| `github_comment_url` | `text` | |
| `publish_error` | `text` | |
| `created_at`, `updated_at` | `timestamptz` | |

Checks:

- `source_type = 'manual'` requires a null `synthesis_run_id`; `task` and `synthesis` require a Run.
- `source_type = 'synthesis'` requires `needs_human_review = true` and non-empty evidence.
- `confidence` is between 0 and 1 when present.
- `translations` must contain `zh` and `ko` objects before a Finding is eligible for approval.

Indexes:

- `(job_id, status, severity, created_at)`;
- partial approved index on `(job_id, severity, id)` where `status = 'approved'`;
- partial human-review index on `(job_id, severity, id)` where `needs_human_review = true`;
- GIN on `translations`, `evidence`.

### `agent_runner.finding_publication_attempts`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `finding_id` | `uuid` FK → `findings.id` | `ON DELETE CASCADE` |
| `attempt_number` | `integer` | |
| `status` | `agent_runner.attempt_status` | |
| `language` | `text` | CHECK: `en`, `zh`, `ko` |
| `github_comment_id`, `github_comment_url` | `bigint`, `text` | |
| `error` | `text` | |
| `metadata` | `jsonb` | Includes deduplicated flag and sanitized context |
| `started_at`, `finished_at`, `created_at` | `timestamptz` | |

Unique: `(finding_id, attempt_number)`.

### `agent_runner.idempotency_keys`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | |
| `actor_user_id` | `uuid` FK → `users.id` | Nullable for system events |
| `key_hash` | `text` | SHA-256 of caller key |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `created_at` | `timestamptz` | |

Unique: `(workspace_id, key_hash)`.

### `agent_runner.github_poll_state`

| Column | Type | Notes |
| --- | --- | --- |
| `repository_id` | `uuid` PK/FK → `repositories.id` | `ON DELETE CASCADE` |
| `etag` | `text` | Home-page ETag |
| `last_polled_at`, `backoff_until` | `timestamptz` | |
| `last_status` | `integer` | |
| `updated_at` | `timestamptz` | |

### `agent_runner.github_poll_pages`

| Column | Type | Notes |
| --- | --- | --- |
| `repository_id` | `uuid` FK → `repositories.id` | Composite PK |
| `page_number` | `integer` | Composite PK, > 0 |
| `etag` | `text` | |
| `snapshot` | `jsonb` | PR page snapshot |
| `next_page` | `integer` | Nullable |
| `next_cursor` | `text` | Nullable |
| `updated_at` | `timestamptz` | |

`ON DELETE CASCADE` from Repository.

### `agent_runner.github_pr_state`

| Column | Type | Notes |
| --- | --- | --- |
| `repository_id` | `uuid` FK → `repositories.id` | Composite PK |
| `pr_number` | `integer` | Composite PK |
| `head_sha` | `text` | 40 hex |
| `updated_at` | `timestamptz` | |

`ON DELETE CASCADE` from Repository.

## 7. Constraint and index conventions

- All tables have explicit primary keys.
- All foreign keys are indexed on the referencing side unless covered by a composite unique/primary index.
- Status and role columns use PostgreSQL ENUMs.
- Mutable configuration rows use `deleted_at`; append-only history does not.
- Partial unique indexes enforce “one active/default/published” rules without excluding historical rows.
- JSONB columns have application Schema validation plus narrow database CHECKs for object/array shape.
- GIN indexes are added only where JSONB is queried, not to every JSONB column by default.
- Queue indexes are partial so completed history does not bloat the active queue index.
- Constraint names follow `<table>_<column>_fkey`, `<table>_<column>_check`, and `<table>_<purpose>_uq` conventions.

## 8. Greenfield policy

No SQLite Job, Finding, polling, or idempotency data is imported. The PostgreSQL schema is designed from scratch, and existing test PRs can be reviewed again against the new model. SQLite remains only for Demo/offline development.

## 9. Alembic baseline shape

The first Alembic revision should:

1. Create schemas and ENUM types.
2. Create all tables, constraints, and indexes in dependency order.
3. Seed `provider_catalog` with `qoder` and `codex`.
4. Seed `issue_catalog` with the initial issue taxonomy.
5. Create no legacy Workspace, User, Task, or staging objects.

Normal application startup must run Alembic migrations explicitly or through a deployment job; it must not perform additive `ALTER TABLE` at runtime.

## 10. Deliberate deferrals

The relational schema is implementation-ready. Remaining delivery details are:

- Exact Settings key catalog and validation messages.
- Physical Alembic DDL and seed scripts.

Synthesis, credential encryption, Prompt/Skill manifests, and GitHub routing behavior are defined in their linked design assets and are not schema deferrals.

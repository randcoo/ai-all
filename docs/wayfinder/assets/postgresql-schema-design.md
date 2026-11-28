# Nexa PostgreSQL Schema Design

Status: proposed Wayfinder resolution asset
Scope: `ai_factory` PostgreSQL database, Alembic baseline, and one-time SQLite import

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
| `agent_runner` | Repositories, Review Jobs/Tasks, raw/final Findings, Synthesis, Prompt/Skill versions, Worker profiles, queue and polling state |
| `migration_stage` | Temporary raw SQLite landing tables used only by the one-time importer |

Alembic owns the `alembic_version` table in its configured schema. Application roles should not own schema objects.

## 3. PostgreSQL ENUM types

| Enum | Values |
| --- | --- |
| `platform.workspace_role` | `owner`, `admin`, `member` |
| `platform.user_status` | `active`, `disabled` |
| `platform.workspace_status` | `active`, `archived` |
| `platform.setting_scope` | `global`, `workspace` |
| `integrations.credential_status` | `active`, `revoked`, `expired` |
| `integrations.github_installation_status` | `active`, `suspended`, `deleted` |
| `agent_runner.review_mode` | `standard`, `custom` |
| `agent_runner.review_source` | `api`, `github_webhook`, `github_poll` |
| `agent_runner.review_job_status` | `queued`, `running`, `aggregating`, `completed`, `failed`, `partial_failed` |
| `agent_runner.review_task_status` | `queued`, `running`, `completed`, `failed` |
| `agent_runner.synthesis_status` | `not_started`, `running`, `succeeded`, `failed` |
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
| `id` | `uuid` PK | |
| `workspace_id` | `uuid` FK → `workspaces.id` | Nullable for global events |
| `actor_user_id` | `uuid` FK → `users.id` | Nullable for system actions |
| `action` | `text` | Stable event code |
| `target_type` | `text` | For example `provider_credential` |
| `target_id` | `uuid` | Nullable |
| `before`, `after` | `jsonb` | Redacted diffs |
| `metadata` | `jsonb` | Non-secret context |
| `created_at` | `timestamptz` | |

Indexes: `(workspace_id, created_at desc)`, `(actor_user_id, created_at desc)`, `(target_type, target_id)`.

## 5. Integration relationships

```mermaid
erDiagram
    provider_catalog ||--o{ provider_credentials : supports
    users ||--o{ provider_credentials : owns
    github_installations ||--o{ workspace_github_installations : serves
    workspaces ||--o{ workspace_github_installations : binds
    github_installations ||--o{ github_webhook_events : emits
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
| `id` | `uuid` PK | |
| `user_id` | `uuid` FK → `users.id` | Credential owner |
| `provider_code` | `text` FK → `provider_catalog.code` | |
| `ciphertext` | `bytea` | Envelope-encrypted Secret |
| `key_version` | `text` | Master-key version |
| `metadata` | `jsonb` | Non-secret auth mode, expiry, config hints |
| `status` | `integrations.credential_status` | Default `active` |
| `created_at`, `updated_at`, `expires_at`, `revoked_at` | `timestamptz` | |
| `deleted_at` | `timestamptz` | |

Partial unique index: one active credential per `(user_id, provider_code)` excluding revoked/expired/deleted rows.

The exact AEAD envelope format is decided in the credential-lifecycle ticket; the schema stores ciphertext and key version without assuming a specific library layout.

### `integrations.github_installations`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `github_installation_id` | `bigint` | Unique GitHub ID |
| `account_login` | `text` | User or organization login |
| `account_type` | `text` | `user` or `organization` |
| `status` | `integrations.github_installation_status` | |
| `permissions` | `jsonb` | Installed permission snapshot |
| `created_at`, `updated_at`, `suspended_at`, `deleted_at` | `timestamptz` | |

### `integrations.workspace_github_installations`

| Column | Type | Notes |
| --- | --- | --- |
| `workspace_id` | `uuid` FK → `workspaces.id` | Composite PK |
| `installation_id` | `uuid` FK → `github_installations.id` | Composite PK |
| `is_primary` | `boolean` | Default true |
| `created_at`, `updated_at` | `timestamptz` | |

Partial unique index: one primary Installation per Workspace.

### `integrations.github_webhook_events`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `delivery_id` | `text` | Unique GitHub delivery ID |
| `installation_id` | `uuid` FK → `github_installations.id` | Nullable for non-installation events |
| `event_type`, `action` | `text` | |
| `repository_id` | `uuid` FK → `agent_runner.repositories.id` | Nullable until resolved |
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
    repositories ||--o{ review_jobs : reviews
    review_jobs ||--o{ review_tasks : contains
    review_tasks ||--o{ review_task_attempts : records
    review_tasks ||--o{ review_task_findings : produces
    review_jobs ||--o{ review_synthesis_runs : synthesizes
    review_synthesis_runs ||--o{ findings : finalizes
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
| `github_repo_id` | `bigint` | GitHub numeric ID |
| `owner`, `name`, `full_name` | `text` | `full_name` remains authoritative slug |
| `default_branch` | `text` | |
| `enabled` | `boolean` | |
| `created_at`, `updated_at`, `deleted_at` | `timestamptz` | |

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
| `content` | `text` | Prompt body |
| `variables_schema` | `jsonb` | Declared variables and validation |
| `created_by` | `uuid` FK → `users.id` | |
| `created_at`, `published_at`, `archived_at` | `timestamptz` | |

Unique: `(template_id, version)`. Partial unique index: one published version per template.

Published/archived versions are immutable.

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
| `manifest` | `jsonb` | Instructions, tools, MCP, Provider adaptations |
| `checksum` | `text` | Content integrity |
| `created_by` | `uuid` FK → `users.id` | |
| `created_at`, `published_at`, `archived_at` | `timestamptz` | |

Unique: `(bundle_id, version)`. Partial unique index: one published version per bundle.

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

Legacy `comment_status`, `comment_error`, and `comment_url` are not carried into the domain table; the importer preserves them in `migration_stage.jobs`.

### `agent_runner.review_tasks`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `role` | `text` | For example `security`, `correctness`, `tests` |
| `required` | `boolean` | Default true |
| `worker_profile_id` | `uuid` FK → `worker_profiles.id` | |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | Snapshot reference |
| `provider_code` | `text` FK → `provider_catalog.code` | Snapshot |
| `provider_credential_id` | `uuid` FK → `provider_credentials.id` | No Secret |
| `credential_owner_user_id` | `uuid` FK → `users.id` | Snapshot owner |
| `prompt_version_id` | `uuid` FK → `prompt_template_versions.id` | Nullable for custom-only run |
| `skill_version_id` | `uuid` FK → `skill_bundle_versions.id` | Nullable |
| `config_snapshot` | `jsonb` | Immutable Provider/tool/policy config |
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

Indexes:

- partial queue index on `(next_attempt_at NULLS FIRST, queued_at, id)` where `status = 'queued'`;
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
| `provider_code` | `text` FK → `provider_catalog.code` | Strong model Provider |
| `model_profile_id` | `uuid` FK → `model_profiles.id` | |
| `provider_credential_id` | `uuid` FK → `provider_credentials.id` | No Secret |
| `credential_owner_user_id` | `uuid` FK → `users.id` | |
| `status` | `agent_runner.synthesis_status` | |
| `input_snapshot`, `output` | `jsonb` | Immutable input and validated output |
| `raw_output`, `error` | `text` | |
| `started_at`, `finished_at`, `created_at` | `timestamptz` | |

Partial unique index: one running Synthesis per Job.

### `agent_runner.finding_sources`

| Column | Type | Notes |
| --- | --- | --- |
| `finding_id` | `uuid` FK → `findings.id` | Composite PK, cascade |
| `task_finding_id` | `uuid` FK → `review_task_findings.id` | Composite PK, cascade |
| `decision` | `text` | CHECK: `accepted`, `merged`, `rewritten`, `rejected`, `needs_human_review` |
| `metadata` | `jsonb` | Sanitized lineage/conflict context |

### `agent_runner.findings`

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `uuid` PK | Preserve legacy UUID |
| `job_id` | `uuid` FK → `review_jobs.id` | `ON DELETE CASCADE` |
| `synthesis_run_id` | `uuid` FK → `review_synthesis_runs.id` | Nullable for legacy/direct import |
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

Indexes:

- `(job_id, status, severity, created_at)`;
- partial approved index on `(job_id, severity, id)` where `status = 'approved'`;
- GIN on `translations`.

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

## 8. SQLite migration mapping

The importer first lands raw rows in `migration_stage`, then transforms them into the target schema inside a controlled cutover.

| SQLite source | PostgreSQL target | Mapping |
| --- | --- | --- |
| `jobs.id` | `review_jobs.id` | Preserve UUID |
| `jobs.request_json.repository` | `repositories.full_name` + `review_jobs.repository_id` | Create/reuse legacy Workspace Repository |
| `jobs.request_json.pr_number/base_branch/head_sha/mode/source` | `review_jobs` columns | Parse and validate |
| `jobs.status` | `review_jobs.status` + default `review_tasks.status` | Parent `running` → `queued`; completed/failed preserved; create one `legacy` Task |
| `jobs.result/raw_output/summary/error` | `review_jobs` and default `review_tasks` | Parse JSON when possible; copy result to Task for lineage |
| `jobs.review_status` | `review_jobs.review_status` | Map legacy values |
| `jobs.comment_*` | `migration_stage.jobs` | Preserve raw legacy metadata only |
| `jobs.request_changes_review_*` | `review_jobs.request_changes_review_*` | Preserve |
| `findings.*` | `findings.*` + `review_task_findings` + `finding_sources` | Preserve final Finding ID; create raw Task Finding and source link |
| `findings.translations_json` | `findings.translations` and Task Finding translations | Parse TEXT JSON into JSONB |
| `idempotency.key_hash/job_id` | `idempotency_keys` | Attach to legacy Workspace |
| `poll_state.repository` | `repositories.full_name` | Resolve legacy Workspace Repository |
| `poll_state.page_state` | `github_poll_pages.snapshot` | Split pages and preserve ETags |
| `pull_request_state.repository/pr_number/head_sha` | `github_pr_state` | Resolve Repository and preserve Head SHA |

Additional import rules:

- Create one `legacy-import` Workspace and a system Owner User if they do not exist.
- Convert ISO timestamp strings to `timestamptz`.
- Convert uppercase severity/side values to lowercase ENUM labels.
- Create one default `legacy` Review Task per imported Job; copy provider/model/prompt/skill references when available, otherwise leave them null for reconfiguration.
- Recompute Task `attempt_count` from legacy attempts, or preserve the counter when no attempt rows exist.
- Create one synthetic `review_task_attempts` row for each legacy Task with `attempts > 0`; exact per-attempt history cannot be reconstructed.
- Create one synthetic publication attempt for Findings that already have GitHub Comment IDs.
- Never import plaintext credentials; legacy environment-only credentials are configured again after cutover.

## 9. Alembic baseline shape

The first Alembic revision should:

1. Create schemas and ENUM types.
2. Create all tables, constraints, and indexes in dependency order.
3. Seed `provider_catalog` with `qoder` and `codex`.
4. Create the legacy Workspace/User only in the import migration, not in the normal application baseline.
5. Keep `migration_stage` objects in a separate revision so they can be dropped after verification.

Normal application startup must run Alembic migrations explicitly or through a deployment job; it must not perform additive `ALTER TABLE` at runtime.

## 10. Deliberate deferrals

The schema is complete enough to implement, while these details belong to dependent tickets:

- Exact Review Task/aggregation transitions and Synthesis input/output contract.
- Exact Settings key catalog and validation messages.
- Exact AEAD ciphertext envelope and key rotation workflow.
- Exact Prompt/Skill manifest fields and interpolation rules.
- Exact GitHub App installation state machine and webhook routing.
- Exact cutover verification and rollback runbook.

These deferrals do not change table ownership, primary relationships, or PostgreSQL type choices.

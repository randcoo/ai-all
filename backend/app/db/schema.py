from datetime import datetime, timezone
import hashlib

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def primary_key() -> Column:
    return Column("id", Uuid(as_uuid=True), primary_key=True)


def timestamps() -> list[Column]:
    return [
        Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
        Column("updated_at", DateTime(timezone=True), nullable=False, default=utc_now),
    ]


def json_column(name: str, *, nullable: bool = False, default: bool = False) -> Column:
    kwargs = {"nullable": nullable}
    if default:
        kwargs["server_default"] = text("'{}'::jsonb")
    return Column(name, JSONB(none_as_null=True), **kwargs)


metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s",
        "uq": "uq_%(table_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

workspace_role = Enum("owner", "admin", "member", name="workspace_role", schema="platform")
user_status = Enum("active", "disabled", name="user_status", schema="platform")
workspace_status = Enum("active", "archived", name="workspace_status", schema="platform")
setting_scope = Enum("global", "workspace", name="setting_scope", schema="platform")
actor_type = Enum("user", "service", "system", name="actor_type", schema="platform")
audit_security_class = Enum("standard", "security", name="audit_security_class", schema="platform")
credential_status = Enum(
    "active", "decrypt_only", "retired", "revoked", "expired",
    name="credential_status", schema="integrations",
)
github_installation_status = Enum(
    "pending", "active", "suspended", "deleted", "error",
    name="github_installation_status", schema="integrations",
)
github_access_mode = Enum(
    "github_app", "service_account_pat", "read_only",
    name="github_access_mode", schema="integrations",
)
github_connection_status = Enum(
    "active", "disabled", "error", name="github_connection_status", schema="integrations",
)
review_mode = Enum("standard", "custom", name="review_mode", schema="agent_runner")
review_source = Enum("api", "github_webhook", "github_poll", name="review_source", schema="agent_runner")
review_job_status = Enum(
    "queued", "running", "aggregating", "completed", "failed", "partial_failed",
    name="review_job_status", schema="agent_runner",
)
review_task_status = Enum(
    "queued", "running", "completed", "failed", name="review_task_status", schema="agent_runner",
)
synthesis_status = Enum(
    "not_started", "running", "succeeded", "failed", "manual",
    name="synthesis_status", schema="agent_runner",
)
review_status = Enum(
    "awaiting_review", "approved", "changes_requested", "published", "partial_failed",
    name="review_status", schema="agent_runner",
)
finding_severity = Enum("p0", "p1", "p2", "p3", name="finding_severity", schema="agent_runner")
finding_side = Enum("left", "right", name="finding_side", schema="agent_runner")
finding_status = Enum(
    "pending", "approved", "rejected", "changes_requested", "publishing", "published", "failed",
    name="finding_status", schema="agent_runner",
)
version_status = Enum("draft", "published", "archived", name="version_status", schema="agent_runner")
skill_source_type = Enum("git", "local", name="skill_source_type", schema="agent_runner")
attempt_status = Enum("running", "succeeded", "failed", name="attempt_status", schema="agent_runner")
error_class = Enum("transient", "permanent", name="error_class", schema="agent_runner")


users = Table(
    "users", metadata, primary_key(),
    Column("email", Text, nullable=False),
    Column("display_name", Text, nullable=False),
    Column("status", user_status, nullable=False, server_default="active"),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    schema="platform",
)

user_identities = Table(
    "user_identities", metadata, primary_key(),
    Column("user_id", Uuid, ForeignKey("platform.users.id", ondelete="RESTRICT"), nullable=False),
    Column("provider", Text, nullable=False),
    Column("subject", Text, nullable=False),
    json_column("metadata", default=True),
    *timestamps(),
    UniqueConstraint("provider", "subject"),
    schema="platform",
)

workspaces = Table(
    "workspaces", metadata, primary_key(),
    Column("slug", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("status", workspace_status, nullable=False, server_default="active"),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("slug"),
    schema="platform",
)

workspace_memberships = Table(
    "workspace_memberships", metadata,
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", Uuid, ForeignKey("platform.users.id", ondelete="CASCADE"), primary_key=True),
    Column("role", workspace_role, nullable=False),
    *timestamps(),
    schema="platform",
)

settings = Table(
    "settings", metadata, primary_key(),
    Column("scope", setting_scope, nullable=False),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE")),
    Column("key", Text, nullable=False),
    Column("value", JSONB, nullable=False),
    Column("schema_version", Integer, nullable=False, server_default="1"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    CheckConstraint(
        "(scope = 'global' AND workspace_id IS NULL) OR "
        "(scope = 'workspace' AND workspace_id IS NOT NULL)",
        name="scope_workspace",
    ),
    schema="platform",
)

feature_flags = Table(
    "feature_flags", metadata, primary_key(),
    Column("scope", setting_scope, nullable=False),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE")),
    Column("code", Text, nullable=False),
    Column("enabled", Boolean, nullable=False),
    Column("reason", Text, nullable=False),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    CheckConstraint(
        "(scope = 'global' AND workspace_id IS NULL) OR "
        "(scope = 'workspace' AND workspace_id IS NOT NULL)",
        name="scope_workspace",
    ),
    schema="platform",
)

audit_events = Table(
    "audit_events", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id")),
    Column("actor_type", actor_type, nullable=False),
    Column("actor_user_id", Uuid, ForeignKey("platform.users.id")),
    Column("auth_method", Text, nullable=False),
    Column("request_id", Text, nullable=False),
    Column("source_ip", Text),
    Column("user_agent", Text),
    Column("action", Text, nullable=False),
    Column("target_type", Text, nullable=False),
    Column("target_id", Text, nullable=False),
    json_column("before", nullable=True),
    json_column("after", nullable=True),
    json_column("metadata", default=True),
    Column("security_class", audit_security_class, nullable=False, server_default="standard"),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    schema="platform",
)

audit_exports = Table(
    "audit_exports", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE")),
    Column("requested_by", Uuid, ForeignKey("platform.users.id", ondelete="SET NULL")),
    Column("status", Text, nullable=False, server_default="pending"),
    json_column("filters", nullable=False),
    Column("row_count", Integer, nullable=False, server_default="0"),
    Column("content", Text),
    Column("error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("completed_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('pending', 'completed', 'failed')", name="status_valid"),
    CheckConstraint("row_count >= 0", name="row_count_non_negative"),
    schema="platform",
)

provider_catalog = Table(
    "provider_catalog", metadata,
    Column("code", Text, primary_key=True),
    Column("display_name", Text, nullable=False),
    json_column("capabilities", default=True),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    *timestamps(),
    schema="integrations",
)

provider_credentials = Table(
    "provider_credentials", metadata, primary_key(),
    Column("user_id", Uuid, ForeignKey("platform.users.id", ondelete="RESTRICT"), nullable=False),
    Column("provider_code", Text, ForeignKey("integrations.provider_catalog.code"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("ciphertext", LargeBinary, nullable=False),
    Column("nonce", LargeBinary, nullable=False),
    Column("wrapped_dek", LargeBinary, nullable=False),
    Column("kek_ref", Text, nullable=False),
    Column("kek_version", Text, nullable=False),
    Column("kek_material_id", Text, nullable=False),
    Column("aead", Text, nullable=False),
    Column("format_version", SmallInteger, nullable=False),
    Column("dek_id", Uuid, nullable=False),
    json_column("metadata", default=True),
    Column("status", credential_status, nullable=False),
    *timestamps(),
    Column("expires_at", DateTime(timezone=True)),
    Column("revoked_at", DateTime(timezone=True)),
    Column("rotated_at", DateTime(timezone=True)),
    Column("last_used_at", DateTime(timezone=True)),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("user_id", "provider_code", "version"),
    CheckConstraint("version > 0", name="version_positive"),
    schema="integrations",
)

credential_key_registry = Table(
    "credential_key_registry", metadata,
    Column("kek_ref", Text, primary_key=True),
    Column("kek_version", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("backup_reference", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("retired_at", DateTime(timezone=True)),
    CheckConstraint("status IN ('active', 'decrypt_only', 'retired')", name="status_valid"),
    schema="integrations",
)

github_enterprise_instances = Table(
    "github_enterprise_instances", metadata, primary_key(),
    Column("host", Text, nullable=False),
    Column("display_name", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    *timestamps(),
    UniqueConstraint("host"),
    schema="integrations",
)

github_app_config = Table(
    "github_app_config", metadata, primary_key(),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("client_id", Text, nullable=False),
    Column("private_key_secret_ref", Text, nullable=False),
    Column("webhook_secret_ref", Text, nullable=False),
    json_column("permissions", default=True),
    json_column("events", default=True),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    *timestamps(),
    schema="integrations",
)

github_installations = Table(
    "github_installations", metadata, primary_key(),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("app_config_id", Uuid, ForeignKey("integrations.github_app_config.id"), nullable=False),
    Column("github_installation_id", BigInteger, nullable=False),
    Column("account_login", Text, nullable=False),
    Column("account_type", Text, nullable=False),
    Column("status", github_installation_status, nullable=False),
    json_column("permissions", default=True),
    Column("token_ciphertext", LargeBinary),
    Column("token_key_version", Text),
    Column("token_expires_at", DateTime(timezone=True)),
    Column("last_sync_at", DateTime(timezone=True)),
    Column("last_error_code", Text),
    Column("last_error", Text),
    Column("failure_count", Integer, nullable=False, server_default="0"),
    *timestamps(),
    Column("suspended_at", DateTime(timezone=True)),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("enterprise_instance_id", "github_installation_id"),
    CheckConstraint("account_type IN ('user', 'organization')", name="account_type_valid"),
    schema="integrations",
)

workspace_github_installations = Table(
    "workspace_github_installations", metadata,
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), primary_key=True),
    Column("installation_id", Uuid, ForeignKey("integrations.github_installations.id", ondelete="CASCADE"), primary_key=True),
    Column("is_primary", Boolean, nullable=False, server_default="true"),
    Column("status", github_connection_status, nullable=False, server_default="active"),
    Column("last_sync_at", DateTime(timezone=True)),
    Column("last_error_code", Text),
    Column("last_error", Text),
    *timestamps(),
    schema="integrations",
)

github_service_account_connections = Table(
    "github_service_account_connections", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("access_mode", github_access_mode, nullable=False),
    Column("token_secret_ref", Text, nullable=False),
    Column("status", github_connection_status, nullable=False),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("last_validated_at", DateTime(timezone=True)),
    Column("last_error_code", Text),
    Column("last_error", Text),
    *timestamps(),
    Column("revoked_at", DateTime(timezone=True)),
    CheckConstraint("access_mode IN ('service_account_pat', 'read_only')", name="access_mode_valid"),
    schema="integrations",
)

github_sync_runs = Table(
    "github_sync_runs", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("installation_id", Uuid, ForeignKey("integrations.github_installations.id")),
    Column("service_account_connection_id", Uuid, ForeignKey("integrations.github_service_account_connections.id")),
    Column("trigger", Text, nullable=False),
    Column("status", Text, nullable=False),
    json_column("stats", default=True),
    Column("error_code", Text),
    Column("error", Text),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    CheckConstraint("trigger IN ('manual', 'scheduled', 'recovery')", name="trigger_valid"),
    CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status_valid"),
    CheckConstraint(
        "(installation_id IS NOT NULL AND service_account_connection_id IS NULL) OR "
        "(installation_id IS NULL AND service_account_connection_id IS NOT NULL)",
        name="connection_exactly_one",
    ),
    schema="integrations",
)

github_webhook_events = Table(
    "github_webhook_events", metadata, primary_key(),
    Column("delivery_id", Text, nullable=False),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("installation_id", Uuid, ForeignKey("integrations.github_installations.id")),
    Column("event_type", Text, nullable=False),
    Column("action", Text),
    Column("repository_id", Uuid, ForeignKey("agent_runner.repositories.id")),
    Column("head_sha", Text),
    Column("payload", JSONB, nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("processed_at", DateTime(timezone=True)),
    Column("status", Text, nullable=False),
    Column("error", Text),
    UniqueConstraint("delivery_id"),
    CheckConstraint("status IN ('received', 'processed', 'ignored', 'failed')", name="status_valid"),
    schema="integrations",
)

tool_runtimes = Table(
    "tool_runtimes", metadata,
    Column("tool_code", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("active_installation_id", Uuid, ForeignKey("integrations.tool_installations.id", use_alter=True)),
    Column("image_fallback_version", Text, nullable=False),
    Column("auto_opt_in", Boolean, nullable=False, server_default="true"),
    Column("auto_update_enabled", Boolean, nullable=False, server_default="true"),
    *timestamps(),
    CheckConstraint("status IN ('image_fallback', 'active', 'updating', 'degraded')", name="status_valid"),
    schema="integrations",
)

tool_installations = Table(
    "tool_installations", metadata, primary_key(),
    Column("tool_code", Text, ForeignKey("integrations.tool_runtimes.tool_code"), nullable=False),
    Column("version", Text, nullable=False),
    Column("operation", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("phase", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("requested_by", Uuid, ForeignKey("platform.users.id")),
    Column("error_code", Text),
    Column("error_message", Text),
    Column("queued_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    *timestamps(),
    CheckConstraint("operation IN ('install', 'update', 'rollback')", name="operation_valid"),
    CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status_valid"),
    CheckConstraint("phase IN ('download', 'verify', 'extract', 'activate', 'self_check')", name="phase_valid"),
    schema="integrations",
)

tool_installation_events = Table(
    "tool_installation_events", metadata, primary_key(),
    Column("installation_id", Uuid, ForeignKey("integrations.tool_installations.id", ondelete="CASCADE"), nullable=False),
    Column("sequence", Integer, nullable=False),
    Column("level", Text, nullable=False),
    Column("code", Text, nullable=False),
    Column("message", Text, nullable=False),
    json_column("metadata", default=True),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    UniqueConstraint("installation_id", "sequence"),
    CheckConstraint("level IN ('info', 'warning', 'error')", name="level_valid"),
    schema="integrations",
)

user_tool_preferences = Table(
    "user_tool_preferences", metadata,
    Column("user_id", Uuid, ForeignKey("platform.users.id", ondelete="CASCADE"), primary_key=True),
    Column("tool_code", Text, ForeignKey("integrations.tool_runtimes.tool_code", ondelete="CASCADE"), primary_key=True),
    Column("enabled", Boolean, nullable=False),
    Column("preferred_installation_id", Uuid, ForeignKey("integrations.tool_installations.id")),
    Column("auto_update", Boolean, nullable=False),
    *timestamps(),
    schema="integrations",
)

worker_instances = Table(
    "worker_instances", metadata, primary_key(),
    Column("pod_name", Text, nullable=False),
    Column("worker_profile_id", Uuid, ForeignKey("agent_runner.worker_profiles.id")),
    Column("image_version", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("current_task_id", Uuid, ForeignKey("agent_runner.review_tasks.id", use_alter=True)),
    Column("last_heartbeat_at", DateTime(timezone=True), nullable=False),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("stopped_at", DateTime(timezone=True)),
    *timestamps(),
    UniqueConstraint("pod_name"),
    CheckConstraint("status IN ('starting', 'online', 'busy', 'draining', 'offline')", name="status_valid"),
    schema="integrations",
)

repositories = Table(
    "repositories", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("enterprise_instance_id", Uuid, ForeignKey("integrations.github_enterprise_instances.id"), nullable=False),
    Column("github_repo_id", BigInteger, nullable=False),
    Column("owner", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("full_name", Text, nullable=False),
    Column("default_branch", Text, nullable=False),
    Column("access_mode", github_access_mode, nullable=False),
    Column("installation_id", Uuid, ForeignKey("integrations.github_installations.id")),
    Column("service_account_connection_id", Uuid, ForeignKey("integrations.github_service_account_connections.id")),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("last_sync_at", DateTime(timezone=True)),
    Column("last_error_code", Text),
    Column("last_error", Text),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    UniqueConstraint("workspace_id", "github_repo_id"),
    CheckConstraint(
        "(access_mode = 'github_app' AND installation_id IS NOT NULL AND service_account_connection_id IS NULL) OR "
        "(access_mode = 'service_account_pat' AND installation_id IS NULL AND service_account_connection_id IS NOT NULL) OR "
        "access_mode = 'read_only'",
        name="access_mode_connection",
    ),
    schema="agent_runner",
)

model_profiles = Table(
    "model_profiles", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("provider_code", Text, ForeignKey("integrations.provider_catalog.code"), nullable=False),
    Column("name", Text, nullable=False),
    Column("model_id", Text, nullable=False),
    json_column("parameters", default=True),
    Column("is_default", Boolean, nullable=False, server_default="false"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    schema="agent_runner",
)

prompt_templates = Table(
    "prompt_templates", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("key", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    schema="agent_runner",
)

prompt_template_versions = Table(
    "prompt_template_versions", metadata, primary_key(),
    Column("template_id", Uuid, ForeignKey("agent_runner.prompt_templates.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("status", version_status, nullable=False),
    Column("manifest", JSONB, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("published_at", DateTime(timezone=True)),
    Column("archived_at", DateTime(timezone=True)),
    UniqueConstraint("template_id", "version"),
    CheckConstraint("version > 0", name="version_positive"),
    CheckConstraint("manifest ->> 'kind' = 'PromptTemplate'", name="manifest_kind"),
    CheckConstraint("manifest ->> 'schema_version' = '1'", name="manifest_schema_version"),
    CheckConstraint("manifest ->> 'version' = version::text", name="manifest_version"),
    CheckConstraint("manifest ->> 'status' = status::text", name="manifest_status"),
    CheckConstraint("checksum ~ '^sha256:[0-9a-f]{64}$'", name="checksum_format"),
    schema="agent_runner",
)

skill_bundles = Table(
    "skill_bundles", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("key", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("source_type", skill_source_type, nullable=False),
    Column("source_uri", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    schema="agent_runner",
)

skill_bundle_versions = Table(
    "skill_bundle_versions", metadata, primary_key(),
    Column("bundle_id", Uuid, ForeignKey("agent_runner.skill_bundles.id", ondelete="CASCADE"), nullable=False),
    Column("version", Integer, nullable=False),
    Column("status", version_status, nullable=False),
    Column("source_ref", Text, nullable=False),
    Column("source_type", skill_source_type, nullable=False, server_default="local"),
    Column("source_uri", Text, nullable=False, server_default=""),
    Column("manifest", JSONB, nullable=False),
    Column("checksum", Text, nullable=False),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("published_at", DateTime(timezone=True)),
    Column("archived_at", DateTime(timezone=True)),
    UniqueConstraint("bundle_id", "version"),
    CheckConstraint("version > 0", name="version_positive"),
    CheckConstraint("manifest ->> 'kind' = 'SkillBundle'", name="manifest_kind"),
    CheckConstraint("manifest ->> 'schema_version' = '1'", name="manifest_schema_version"),
    CheckConstraint("manifest ->> 'version' = version::text", name="manifest_version"),
    CheckConstraint("manifest ->> 'status' = status::text", name="manifest_status"),
    CheckConstraint("checksum ~ '^sha256:[0-9a-f]{64}$'", name="checksum_format"),
    schema="agent_runner",
)

worker_profiles = Table(
    "worker_profiles", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("name", Text, nullable=False),
    Column("task_concurrency", SmallInteger, nullable=False, server_default="1"),
    Column("default_model_profile_id", Uuid, ForeignKey("agent_runner.model_profiles.id"), nullable=False),
    Column("default_prompt_version_id", Uuid, ForeignKey("agent_runner.prompt_template_versions.id"), nullable=False),
    Column("default_skill_version_id", Uuid, ForeignKey("agent_runner.skill_bundle_versions.id")),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    CheckConstraint("task_concurrency = 1", name="single_task_concurrency"),
    schema="agent_runner",
)

review_plans = Table(
    "review_plans", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("key", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    Column("created_by", Uuid, ForeignKey("platform.users.id")),
    Column("updated_by", Uuid, ForeignKey("platform.users.id")),
    *timestamps(),
    Column("deleted_at", DateTime(timezone=True)),
    schema="agent_runner",
)

review_plan_items = Table(
    "review_plan_items", metadata, primary_key(),
    Column("plan_id", Uuid, ForeignKey("agent_runner.review_plans.id", ondelete="CASCADE"), nullable=False),
    Column("role", Text, nullable=False),
    Column("required", Boolean, nullable=False, server_default="true"),
    Column("order", Integer, nullable=False),
    Column("worker_profile_id", Uuid, ForeignKey("agent_runner.worker_profiles.id"), nullable=False),
    Column("model_profile_id", Uuid, ForeignKey("agent_runner.model_profiles.id"), nullable=False),
    Column("prompt_version_id", Uuid, ForeignKey("agent_runner.prompt_template_versions.id")),
    Column("skill_version_id", Uuid, ForeignKey("agent_runner.skill_bundle_versions.id")),
    *timestamps(),
    UniqueConstraint("plan_id", "role", "model_profile_id"),
    CheckConstraint('"order" > 0', name="order_positive"),
    schema="agent_runner",
)

issue_catalog = Table(
    "issue_catalog", metadata,
    Column("code", Text, primary_key=True),
    Column("display_name", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("default_severity", finding_severity),
    Column("enabled", Boolean, nullable=False, server_default="true"),
    *timestamps(),
    schema="agent_runner",
)

review_jobs = Table(
    "review_jobs", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("repository_id", Uuid, ForeignKey("agent_runner.repositories.id", ondelete="CASCADE"), nullable=False),
    Column("pr_number", Integer, nullable=False),
    Column("base_branch", Text, nullable=False),
    Column("head_sha", Text, nullable=False),
    Column("mode", review_mode, nullable=False),
    Column("custom_prompt", Text),
    Column("source", review_source, nullable=False),
    Column("status", review_job_status, nullable=False),
    Column("review_status", review_status, nullable=False, server_default="awaiting_review"),
    Column("synthesis_status", synthesis_status, nullable=False, server_default="not_started"),
    Column("manual_synthesis", Boolean, nullable=False, server_default="false"),
    Column("automation_created", Boolean, nullable=False, server_default="false"),
    json_column("request_snapshot"),
    json_column("config_snapshot"),
    json_column("result", nullable=True),
    Column("raw_output", Text),
    Column("summary", Text),
    Column("error", Text),
    Column("queued_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    Column("request_changes_review_id", BigInteger),
    Column("request_changes_review_url", Text),
    Column("request_changes_review_event", Text),
    Column("request_changes_review_fallback", Text),
    *timestamps(),
    UniqueConstraint("repository_id", "pr_number", "head_sha"),
    CheckConstraint("pr_number > 0", name="pr_number_positive"),
    CheckConstraint("head_sha ~ '^[0-9a-f]{40}$'", name="head_sha_format"),
    CheckConstraint(
        "request_changes_review_event IS NULL OR request_changes_review_event IN ('REQUEST_CHANGES', 'COMMENT')",
        name="request_changes_event_valid",
    ),
    schema="agent_runner",
)

review_tasks = Table(
    "review_tasks", metadata, primary_key(),
    Column("job_id", Uuid, ForeignKey("agent_runner.review_jobs.id", ondelete="CASCADE"), nullable=False),
    Column("plan_item_id", Uuid, ForeignKey("agent_runner.review_plan_items.id", ondelete="RESTRICT"), nullable=False),
    Column("role", Text, nullable=False),
    Column("required", Boolean, nullable=False, server_default="true"),
    Column("order", Integer, nullable=False),
    Column("worker_profile_id", Uuid, ForeignKey("agent_runner.worker_profiles.id"), nullable=False),
    Column("model_profile_id", Uuid, ForeignKey("agent_runner.model_profiles.id"), nullable=False),
    Column("provider_code", Text, ForeignKey("integrations.provider_catalog.code"), nullable=False),
    Column("provider_credential_id", Uuid, ForeignKey("integrations.provider_credentials.id"), nullable=False),
    Column("credential_version", Integer, nullable=False),
    Column("credential_kek_version", Text, nullable=False),
    Column("credential_status_snapshot", credential_status, nullable=False),
    Column("credential_owner_user_id", Uuid, ForeignKey("platform.users.id"), nullable=False),
    Column("prompt_version_id", Uuid, ForeignKey("agent_runner.prompt_template_versions.id")),
    Column("skill_version_id", Uuid, ForeignKey("agent_runner.skill_bundle_versions.id")),
    json_column("prompt_snapshot", nullable=True),
    json_column("skill_snapshot", nullable=True),
    Column("prompt_checksum", Text),
    Column("skill_checksum", Text),
    json_column("config_snapshot"),
    Column("status", review_task_status, nullable=False, server_default="queued"),
    Column("attempt_count", Integer, nullable=False, server_default="0"),
    Column("auto_retry_remaining", SmallInteger, nullable=False, server_default="3"),
    Column("next_attempt_at", DateTime(timezone=True)),
    Column("last_error_class", error_class),
    Column("last_error", Text),
    Column("worker_id", Uuid, ForeignKey("integrations.worker_instances.id")),
    Column("lease_expires_at", DateTime(timezone=True)),
    json_column("result", nullable=True),
    Column("raw_output", Text),
    Column("summary", Text),
    Column("error", Text),
    Column("queued_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("started_at", DateTime(timezone=True)),
    Column("finished_at", DateTime(timezone=True)),
    *timestamps(),
    UniqueConstraint("job_id", "role", "model_profile_id"),
    CheckConstraint('"order" > 0', name="order_positive"),
    CheckConstraint("credential_version > 0", name="credential_version_positive"),
    CheckConstraint(
        "(prompt_version_id IS NULL AND prompt_snapshot IS NULL AND prompt_checksum IS NULL) OR "
        "(prompt_version_id IS NOT NULL AND prompt_snapshot IS NOT NULL AND prompt_checksum IS NOT NULL)",
        name="prompt_snapshot_consistency",
    ),
    CheckConstraint(
        "(skill_version_id IS NULL AND skill_snapshot IS NULL AND skill_checksum IS NULL) OR "
        "(skill_version_id IS NOT NULL AND skill_snapshot IS NOT NULL AND skill_checksum IS NOT NULL)",
        name="skill_snapshot_consistency",
    ),
    CheckConstraint(
        "prompt_checksum IS NULL OR prompt_checksum ~ '^sha256:[0-9a-f]{64}$'",
        name="prompt_checksum_format",
    ),
    CheckConstraint(
        "skill_checksum IS NULL OR skill_checksum ~ '^sha256:[0-9a-f]{64}$'",
        name="skill_checksum_format",
    ),
    schema="agent_runner",
)

review_task_attempts = Table(
    "review_task_attempts", metadata, primary_key(),
    Column("task_id", Uuid, ForeignKey("agent_runner.review_tasks.id", ondelete="CASCADE"), nullable=False),
    Column("attempt_number", Integer, nullable=False),
    Column("worker_id", Uuid, ForeignKey("integrations.worker_instances.id"), nullable=False),
    Column("worker_profile_id", Uuid, ForeignKey("agent_runner.worker_profiles.id"), nullable=False),
    Column("status", attempt_status, nullable=False),
    Column("error_class", error_class),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("finished_at", DateTime(timezone=True)),
    Column("error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    UniqueConstraint("task_id", "attempt_number"),
    CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
    schema="agent_runner",
)

review_task_findings = Table(
    "review_task_findings", metadata, primary_key(),
    Column("task_id", Uuid, ForeignKey("agent_runner.review_tasks.id", ondelete="CASCADE"), nullable=False),
    Column("severity", finding_severity, nullable=False),
    Column("issue_type", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("path", Text, nullable=False),
    Column("line", Integer, nullable=False),
    Column("side", finding_side, nullable=False),
    Column("body", Text, nullable=False),
    Column("suggestion", Text, nullable=False),
    json_column("translations", nullable=True),
    Column("fingerprint", Text, nullable=False),
    Column("possible_duplicate", Boolean, nullable=False, server_default="false"),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    CheckConstraint("line > 0", name="line_positive"),
    schema="agent_runner",
)

review_synthesis_runs = Table(
    "review_synthesis_runs", metadata, primary_key(),
    Column("job_id", Uuid, ForeignKey("agent_runner.review_jobs.id", ondelete="CASCADE"), nullable=False),
    Column("attempt_number", Integer, nullable=False, server_default="1"),
    Column("provider_code", Text, ForeignKey("integrations.provider_catalog.code"), nullable=False),
    Column("model_profile_id", Uuid, ForeignKey("agent_runner.model_profiles.id"), nullable=False),
    Column("provider_credential_id", Uuid, ForeignKey("integrations.provider_credentials.id"), nullable=False),
    Column("credential_version", Integer, nullable=False),
    Column("credential_kek_version", Text, nullable=False),
    Column("credential_status_snapshot", credential_status, nullable=False),
    Column("credential_owner_user_id", Uuid, ForeignKey("platform.users.id"), nullable=False),
    Column("prompt_version_id", Uuid, ForeignKey("agent_runner.prompt_template_versions.id"), nullable=False),
    Column("contract_version", Integer, nullable=False),
    json_column("config_snapshot", default=True),
    Column("status", synthesis_status, nullable=False),
    json_column("input_snapshot"),
    json_column("output", nullable=True),
    Column("input_hash", Text),
    Column("output_hash", Text),
    json_column("validation_result", nullable=True),
    Column("provider_retry_count", SmallInteger, nullable=False, server_default="0"),
    Column("repair_count", SmallInteger, nullable=False, server_default="0"),
    json_column("usage", nullable=True),
    Column("raw_output", Text),
    Column("error", Text),
    Column("duration_ms", Integer),
    Column("started_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("finished_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    UniqueConstraint("job_id", "attempt_number"),
    CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
    CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="run_status_valid"),
    schema="agent_runner",
)
Index(
    "uq_review_synthesis_runs_active_job",
    review_synthesis_runs.c.job_id,
    unique=True,
    postgresql_where=text("status = 'running'"),
)

review_synthesis_decisions = Table(
    "review_synthesis_decisions", metadata,
    Column("run_id", Uuid, ForeignKey("agent_runner.review_synthesis_runs.id", ondelete="CASCADE"), primary_key=True),
    Column("task_finding_id", Uuid, ForeignKey("agent_runner.review_task_findings.id", ondelete="CASCADE"), primary_key=True),
    Column("decision", Text, nullable=False),
    Column("target_final_id", Uuid, ForeignKey("agent_runner.findings.id", ondelete="RESTRICT")),
    Column("cluster_id", Uuid, nullable=False),
    Column("rationale", Text, nullable=False),
    json_column("metadata", default=True),
    CheckConstraint(
        "decision IN ('accepted', 'merged', 'rewritten', 'rejected', 'needs_human_review')",
        name="decision_valid",
    ),
    CheckConstraint(
        "(decision = 'rejected' AND target_final_id IS NULL) OR "
        "(decision <> 'rejected' AND target_final_id IS NOT NULL)",
        name="target_consistency",
    ),
    schema="agent_runner",
)

review_finding_clusters = Table(
    "review_finding_clusters", metadata,
    Column("run_id", Uuid, ForeignKey("agent_runner.review_synthesis_runs.id", ondelete="CASCADE"), primary_key=True),
    Column("cluster_id", Uuid, primary_key=True),
    Column("fingerprint", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    schema="agent_runner",
)

review_finding_cluster_sources = Table(
    "review_finding_cluster_sources", metadata,
    Column("run_id", Uuid, primary_key=True),
    Column("cluster_id", Uuid, primary_key=True),
    Column("task_finding_id", Uuid, ForeignKey("agent_runner.review_task_findings.id", ondelete="CASCADE"), primary_key=True),
    ForeignKeyConstraint(
        ["run_id", "cluster_id"],
        [
            "agent_runner.review_finding_clusters.run_id",
            "agent_runner.review_finding_clusters.cluster_id",
        ],
        ondelete="CASCADE",
    ),
    schema="agent_runner",
)

finding_sources = Table(
    "finding_sources", metadata,
    Column("finding_id", Uuid, ForeignKey("agent_runner.findings.id", ondelete="CASCADE"), primary_key=True),
    Column("task_finding_id", Uuid, ForeignKey("agent_runner.review_task_findings.id", ondelete="CASCADE"), primary_key=True),
    Column("decision", Text, nullable=False),
    json_column("metadata", default=True),
    CheckConstraint(
        "decision IN ('accepted', 'merged', 'rewritten', 'needs_human_review')",
        name="decision_valid",
    ),
    schema="agent_runner",
)

findings = Table(
    "findings", metadata, primary_key(),
    Column("version", Integer, nullable=False, server_default="1"),
    Column("job_id", Uuid, ForeignKey("agent_runner.review_jobs.id", ondelete="CASCADE"), nullable=False),
    Column("synthesis_run_id", Uuid, ForeignKey("agent_runner.review_synthesis_runs.id")),
    Column("source_type", Text, nullable=False),
    Column("confidence", Numeric(4, 3)),
    Column("needs_human_review", Boolean, nullable=False, server_default="false"),
    json_column("evidence", default=True),
    Column("severity", finding_severity, nullable=False),
    Column("issue_type", Text, nullable=False),
    Column("fingerprint", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("path", Text, nullable=False),
    Column("line", Integer, nullable=False),
    Column("side", finding_side, nullable=False),
    Column("body", Text, nullable=False),
    Column("suggestion", Text, nullable=False),
    json_column("translations"),
    Column("status", finding_status, nullable=False, server_default="pending"),
    Column("reviewer_note", Text),
    Column("github_comment_id", BigInteger),
    Column("github_comment_url", Text),
    Column("publish_error", Text),
    *timestamps(),
    CheckConstraint("source_type IN ('task', 'synthesis', 'manual')", name="source_type_valid"),
    CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence_range"),
    CheckConstraint(
        "(source_type = 'manual' AND synthesis_run_id IS NULL) OR "
        "(source_type IN ('task', 'synthesis') AND synthesis_run_id IS NOT NULL)",
        name="synthesis_run_consistency",
    ),
    CheckConstraint(
        "source_type <> 'synthesis' OR "
        "(needs_human_review = true AND jsonb_array_length(evidence) > 0)",
        name="synthesis_evidence_required",
    ),
    CheckConstraint("line > 0", name="line_positive"),
    CheckConstraint(
        "status <> 'approved' OR "
        "(translations ? 'zh' AND translations ? 'ko' AND "
        "jsonb_typeof(translations -> 'zh') = 'object' AND "
        "jsonb_typeof(translations -> 'ko') = 'object')",
        name="approved_translations_required",
    ),
    schema="agent_runner",
)

finding_publication_attempts = Table(
    "finding_publication_attempts", metadata, primary_key(),
    Column("finding_id", Uuid, ForeignKey("agent_runner.findings.id", ondelete="CASCADE"), nullable=False),
    Column("attempt_number", Integer, nullable=False),
    Column("status", attempt_status, nullable=False),
    Column("language", Text, nullable=False),
    Column("github_comment_id", BigInteger),
    Column("github_comment_url", Text),
    Column("error", Text),
    json_column("metadata", default=True),
    Column("started_at", DateTime(timezone=True), nullable=False, default=utc_now),
    Column("finished_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    UniqueConstraint("finding_id", "attempt_number"),
    CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
    CheckConstraint("language IN ('en', 'zh', 'ko')", name="language_valid"),
    schema="agent_runner",
)

idempotency_keys = Table(
    "idempotency_keys", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("actor_user_id", Uuid, ForeignKey("platform.users.id")),
    Column("key_hash", Text, nullable=False),
    Column("job_id", Uuid, ForeignKey("agent_runner.review_jobs.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, default=utc_now),
    UniqueConstraint("workspace_id", "key_hash"),
    schema="agent_runner",
)

remediation_runs = Table(
    "remediation_runs", metadata, primary_key(),
    Column("workspace_id", Uuid, ForeignKey("platform.workspaces.id", ondelete="CASCADE"), nullable=False),
    Column("job_id", Uuid, ForeignKey("agent_runner.review_jobs.id", ondelete="CASCADE"), nullable=False),
    Column("actor_user_id", Uuid, ForeignKey("platform.users.id"), nullable=False),
    Column("max_rounds", SmallInteger, nullable=False, server_default="2"),
    Column("round_count", SmallInteger, nullable=False, server_default="0"),
    Column("status", Text, nullable=False),
    json_column("findings_snapshot", nullable=True),
    Column("base_branch", Text, nullable=False),
    Column("source_head_sha", Text, nullable=False),
    Column("head_sha", Text),
    Column("branch_name", Text),
    Column("pr_number", Integer),
    Column("pr_url", Text),
    json_column("required_checks", nullable=True),
    Column("worker_name", Text),
    Column("lease_expires_at", DateTime(timezone=True)),
    Column("error", Text),
    Column("merged_at", DateTime(timezone=True)),
    *timestamps(),
    UniqueConstraint("job_id"),
    CheckConstraint("max_rounds = 2", name="remediation_max_rounds_two"),
    CheckConstraint("round_count BETWEEN 0 AND 2", name="remediation_round_count_bounded"),
    CheckConstraint(
        "status IN ('queued', 'running', 'awaiting_review', 'awaiting_checks', 'blocked', 'merged', 'failed')",
        name="remediation_status_valid",
    ),
    CheckConstraint(
        "(pr_number IS NULL AND pr_url IS NULL) OR (pr_number > 0 AND pr_url IS NOT NULL)",
        name="remediation_pull_request_consistency",
    ),
    CheckConstraint("source_head_sha ~ '^[0-9a-f]{40}$'", name="remediation_source_head_format"),
    CheckConstraint("head_sha IS NULL OR head_sha ~ '^[0-9a-f]{40}$'", name="remediation_head_format"),
    schema="agent_runner",
)
Index("uq_remediation_runs_active_job", remediation_runs.c.job_id, unique=True, postgresql_where=text("status <> 'merged' AND status <> 'failed'"))
github_poll_state = Table(
    "github_poll_state", metadata,
    Column("repository_id", Uuid, ForeignKey("agent_runner.repositories.id", ondelete="CASCADE"), primary_key=True),
    Column("etag", Text),
    Column("last_polled_at", DateTime(timezone=True)),
    Column("backoff_until", DateTime(timezone=True)),
    Column("last_status", Integer),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=utc_now),
    schema="agent_runner",
)

github_poll_pages = Table(
    "github_poll_pages", metadata,
    Column("repository_id", Uuid, ForeignKey("agent_runner.repositories.id", ondelete="CASCADE"), primary_key=True),
    Column("page_number", Integer, primary_key=True),
    Column("etag", Text),
    json_column("snapshot", nullable=True),
    Column("next_page", Integer),
    Column("next_cursor", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=utc_now),
    CheckConstraint("page_number > 0", name="page_number_positive"),
    schema="agent_runner",
)

github_pr_state = Table(
    "github_pr_state", metadata,
    Column("repository_id", Uuid, ForeignKey("agent_runner.repositories.id", ondelete="CASCADE"), primary_key=True),
    Column("pr_number", Integer, primary_key=True),
    Column("head_sha", Text, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, default=utc_now),
    CheckConstraint("pr_number > 0", name="pr_number_positive"),
    CheckConstraint("head_sha ~ '^[0-9a-f]{40}$'", name="head_sha_format"),
    schema="agent_runner",
)

Index("uq_users_email_lower", text("lower(email)"), unique=True, _table=users)
Index("ix_platform_settings_global_key", settings.c.key, unique=True, postgresql_where=text("scope = 'global'"))
Index("ix_platform_settings_workspace_key", settings.c.workspace_id, settings.c.key, unique=True, postgresql_where=text("scope = 'workspace'"))
Index("ix_platform_feature_flags_global_code", feature_flags.c.code, unique=True, postgresql_where=text("scope = 'global'"))
Index("ix_platform_feature_flags_workspace_code", feature_flags.c.workspace_id, feature_flags.c.code, unique=True, postgresql_where=text("scope = 'workspace'"))
Index("ix_platform_audit_workspace_created", audit_events.c.workspace_id, audit_events.c.created_at.desc(), audit_events.c.id.desc())
Index("ix_platform_audit_actor_created", audit_events.c.actor_user_id, audit_events.c.created_at.desc())
Index("ix_platform_audit_action_created", audit_events.c.action, audit_events.c.created_at.desc())
Index("ix_platform_audit_target_created", audit_events.c.target_type, audit_events.c.target_id, audit_events.c.created_at.desc())
Index("ix_platform_audit_security", audit_events.c.created_at.desc(), postgresql_where=text("security_class = 'security'"))
Index("ix_platform_audit_exports_workspace_created", audit_exports.c.workspace_id, audit_exports.c.created_at.desc(), audit_exports.c.id.desc())
Index("ix_platform_audit_exports_status_created", audit_exports.c.status, audit_exports.c.created_at.desc())
Index("ix_audit_exports_requested_by_fk", audit_exports.c.requested_by)

Index("uq_integrations_credential_active", provider_credentials.c.user_id, provider_credentials.c.provider_code, unique=True, postgresql_where=text("status = 'active'"))
Index("ix_integrations_workspace_github_primary", workspace_github_installations.c.workspace_id, unique=True, postgresql_where=text("is_primary = true"))
Index("ix_integrations_service_account_active", github_service_account_connections.c.workspace_id, github_service_account_connections.c.enterprise_instance_id, unique=True, postgresql_where=text("status = 'active'"))
Index("ix_integrations_webhook_status_received", github_webhook_events.c.status, github_webhook_events.c.received_at)
Index("ix_integrations_tool_installation_active", tool_installations.c.tool_code, unique=True, postgresql_where=text("status IN ('queued', 'running')"))
Index("ix_integrations_tool_event_installation", tool_installation_events.c.installation_id, tool_installation_events.c.sequence)
Index("ix_integrations_worker_status_heartbeat", worker_instances.c.status, worker_instances.c.last_heartbeat_at)

Index("uq_agent_repository_full_name", repositories.c.workspace_id, repositories.c.full_name, unique=True, postgresql_where=text("deleted_at IS NULL"))
Index("uq_agent_model_profile_name", model_profiles.c.workspace_id, model_profiles.c.name, unique=True, postgresql_where=text("deleted_at IS NULL"))
Index("uq_agent_model_profile_default", model_profiles.c.workspace_id, model_profiles.c.provider_code, unique=True, postgresql_where=text("is_default = true AND deleted_at IS NULL"))
Index("uq_agent_prompt_template_key", prompt_templates.c.workspace_id, prompt_templates.c.key, unique=True, postgresql_where=text("deleted_at IS NULL"))
Index("uq_agent_prompt_published", prompt_template_versions.c.template_id, unique=True, postgresql_where=text("status = 'published'"))
Index("uq_agent_skill_bundle_key", skill_bundles.c.workspace_id, skill_bundles.c.key, unique=True, postgresql_where=text("deleted_at IS NULL"))
Index("uq_agent_skill_published", skill_bundle_versions.c.bundle_id, unique=True, postgresql_where=text("status = 'published'"))
Index("uq_agent_worker_profile_enabled", worker_profiles.c.workspace_id, unique=True, postgresql_where=text("enabled = true AND deleted_at IS NULL"))
Index("uq_agent_review_plan_key", review_plans.c.workspace_id, review_plans.c.key, unique=True, postgresql_where=text("deleted_at IS NULL"))
Index("ix_agent_review_job_workspace_status", review_jobs.c.workspace_id, review_jobs.c.status, review_jobs.c.created_at.desc())
Index("ix_agent_review_job_repository_pr", review_jobs.c.repository_id, review_jobs.c.pr_number, review_jobs.c.created_at.desc())
Index("ix_agent_review_job_synthesis", review_jobs.c.synthesis_status, review_jobs.c.created_at.desc())
Index("ix_agent_review_task_queue", review_tasks.c.required.desc(), review_tasks.c.order, review_tasks.c.next_attempt_at, review_tasks.c.queued_at, review_tasks.c.id, postgresql_where=text("status = 'queued'"))
Index("ix_agent_review_task_lease", review_tasks.c.lease_expires_at, postgresql_where=text("status = 'running'"))
Index("ix_agent_review_task_job_status", review_tasks.c.job_id, review_tasks.c.status, review_tasks.c.role)
Index("ix_agent_review_task_worker", review_tasks.c.worker_id, review_tasks.c.status)
Index("ix_agent_task_attempt_task", review_task_attempts.c.task_id, review_task_attempts.c.attempt_number)
Index("ix_agent_task_finding_task", review_task_findings.c.task_id, review_task_findings.c.severity, review_task_findings.c.issue_type)
Index("ix_agent_task_finding_fingerprint", review_task_findings.c.fingerprint)
Index("ix_agent_task_finding_translations", review_task_findings.c.translations, postgresql_using="gin")
Index("ix_agent_synthesis_job_attempt", review_synthesis_runs.c.job_id, review_synthesis_runs.c.attempt_number.desc())
Index("uq_agent_synthesis_running", review_synthesis_runs.c.job_id, unique=True, postgresql_where=text("status = 'running'"))
Index("ix_agent_synthesis_provider_created", review_synthesis_runs.c.provider_code, review_synthesis_runs.c.created_at.desc())
Index("ix_agent_synthesis_decision_target", review_synthesis_decisions.c.target_final_id)
Index("ix_agent_synthesis_decision_run", review_synthesis_decisions.c.run_id, review_synthesis_decisions.c.decision)
Index("ix_agent_finding_job_status", findings.c.job_id, findings.c.status, findings.c.severity, findings.c.created_at)
Index("ix_agent_finding_approved", findings.c.job_id, findings.c.severity, findings.c.id, postgresql_where=text("status = 'approved'"))
Index("ix_agent_finding_human_review", findings.c.job_id, findings.c.severity, findings.c.id, postgresql_where=text("needs_human_review = true"))
Index("ix_agent_finding_translations", findings.c.translations, postgresql_using="gin")
Index("ix_agent_finding_evidence", findings.c.evidence, postgresql_using="gin")
Index("ix_agent_publication_finding", finding_publication_attempts.c.finding_id, finding_publication_attempts.c.attempt_number)


def _foreign_key_index_name(table_name: str, column_name: str) -> str:
    name = f"ix_{table_name}_{column_name}_fk"
    if len(name) <= 63:
        return name
    digest = hashlib.sha1(name.encode()).hexdigest()[:8]
    return f"{name[:54]}_{digest}"


for _table in metadata.tables.values():
    for _constraint in _table.foreign_key_constraints:
        if len(_constraint.columns) != 1:
            continue
        _column = next(iter(_constraint.columns))
        _covered = _column.name in _table.primary_key.columns.keys() or any(
            _column is next(iter(constraint.columns))
            for constraint in _table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint" and len(constraint.columns)
        ) or any(
            index.columns and _column is index.columns[0]
            for index in _table.indexes
        )
        if not _covered:
            Index(_foreign_key_index_name(_table.name, _column.name), _column)

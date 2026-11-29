"""greenfield PostgreSQL baseline

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db import schema as domain


revision: str = "0001_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS platform")
    op.execute("CREATE SCHEMA IF NOT EXISTS integrations")
    op.execute("CREATE SCHEMA IF NOT EXISTS agent_runner")
    domain.metadata.create_all(bind=op.get_bind(), checkfirst=True)

    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_published_version_update()
        RETURNS trigger AS $$
        BEGIN
            IF OLD.status IN ('published', 'archived')
               AND (NEW.manifest IS DISTINCT FROM OLD.manifest
                    OR NEW.version IS DISTINCT FROM OLD.version
                    OR NEW.checksum IS DISTINCT FROM OLD.checksum) THEN
                RAISE EXCEPTION 'published or archived manifest content is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER prompt_template_version_immutable
        BEFORE UPDATE ON agent_runner.prompt_template_versions
        FOR EACH ROW EXECUTE FUNCTION agent_runner.prevent_published_version_update();
        """
    )
    op.execute(
        """
        CREATE TRIGGER skill_bundle_version_immutable
        BEFORE UPDATE ON agent_runner.skill_bundle_versions
        FOR EACH ROW EXECUTE FUNCTION agent_runner.prevent_published_version_update();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_review_job_snapshot_update()
        RETURNS trigger AS $$
        BEGIN
            IF ROW(NEW.request_snapshot, NEW.config_snapshot)
               IS DISTINCT FROM ROW(OLD.request_snapshot, OLD.config_snapshot) THEN
                RAISE EXCEPTION 'review job snapshots are immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER review_job_snapshot_immutable
        BEFORE UPDATE ON agent_runner.review_jobs
        FOR EACH ROW EXECUTE FUNCTION agent_runner.prevent_review_job_snapshot_update();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_review_task_snapshot_update()
        RETURNS trigger AS $$
        BEGIN
            IF ROW(
                NEW.job_id, NEW.plan_item_id, NEW.role, NEW.required, NEW."order",
                NEW.worker_profile_id, NEW.model_profile_id, NEW.provider_code,
                NEW.provider_credential_id, NEW.credential_version,
                NEW.credential_kek_version, NEW.credential_status_snapshot,
                NEW.credential_owner_user_id, NEW.prompt_version_id,
                NEW.skill_version_id, NEW.prompt_snapshot, NEW.skill_snapshot,
                NEW.prompt_checksum, NEW.skill_checksum, NEW.config_snapshot
            ) IS DISTINCT FROM ROW(
                OLD.job_id, OLD.plan_item_id, OLD.role, OLD.required, OLD."order",
                OLD.worker_profile_id, OLD.model_profile_id, OLD.provider_code,
                OLD.provider_credential_id, OLD.credential_version,
                OLD.credential_kek_version, OLD.credential_status_snapshot,
                OLD.credential_owner_user_id, OLD.prompt_version_id,
                OLD.skill_version_id, OLD.prompt_snapshot, OLD.skill_snapshot,
                OLD.prompt_checksum, OLD.skill_checksum, OLD.config_snapshot
            ) THEN
                RAISE EXCEPTION 'review task execution snapshot is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER review_task_snapshot_immutable
        BEFORE UPDATE ON agent_runner.review_tasks
        FOR EACH ROW EXECUTE FUNCTION agent_runner.prevent_review_task_snapshot_update();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_synthesis_snapshot_update()
        RETURNS trigger AS $$
        BEGIN
            IF ROW(
                NEW.job_id, NEW.attempt_number, NEW.provider_code,
                NEW.model_profile_id, NEW.provider_credential_id,
                NEW.credential_version, NEW.credential_kek_version,
                NEW.credential_status_snapshot, NEW.credential_owner_user_id,
                NEW.prompt_version_id, NEW.contract_version, NEW.input_snapshot
            ) IS DISTINCT FROM ROW(
                OLD.job_id, OLD.attempt_number, OLD.provider_code,
                OLD.model_profile_id, OLD.provider_credential_id,
                OLD.credential_version, OLD.credential_kek_version,
                OLD.credential_status_snapshot, OLD.credential_owner_user_id,
                OLD.prompt_version_id, OLD.contract_version, OLD.input_snapshot
            ) THEN
                RAISE EXCEPTION 'synthesis execution snapshot is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER synthesis_snapshot_immutable
        BEFORE UPDATE ON agent_runner.review_synthesis_runs
        FOR EACH ROW EXECUTE FUNCTION agent_runner.prevent_synthesis_snapshot_update();
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION platform.enforce_audit_append_only()
        RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_user = 'nexa_audit_retention' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'audit events are append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_append_only
        BEFORE UPDATE OR DELETE ON platform.audit_events
        FOR EACH ROW EXECUTE FUNCTION platform.enforce_audit_append_only();
        """
    )

    connection = op.get_bind()
    connection.execute(
        domain.provider_catalog.insert(),
        [
            {
                "code": "qoder",
                "display_name": "Qoder",
                "capabilities": {"structured_output": True, "skills": True, "tools": ["Read", "Grep", "Glob"], "auth_modes": ["pat"]},
                "enabled": True,
            },
            {
                "code": "codex",
                "display_name": "Codex",
                "capabilities": {"structured_output": True, "skills": True, "tools": ["read_only_profile"], "auth_modes": ["api_key"]},
                "enabled": True,
            },
        ],
    )
    issue_rows = [
        ("correctness", "Correctness", "Incorrect behavior or logic", "p1"),
        ("security", "Security", "Security-sensitive weakness", "p1"),
        ("tests", "Tests", "Missing or incorrect tests", "p2"),
        ("error_handling", "Error Handling", "Unsafe or incomplete failure handling", "p2"),
        ("performance", "Performance", "Avoidable performance regression", "p2"),
        ("maintainability", "Maintainability", "Maintainability or clarity problem", "p3"),
        ("documentation", "Documentation", "Incorrect or missing documentation", "p3"),
        ("other", "Other", "Unclassified review opinion", "p3"),
    ]
    connection.execute(
        domain.issue_catalog.insert(),
        [
            {
                "code": code,
                "display_name": display_name,
                "description": description,
                "default_severity": severity,
                "enabled": True,
            }
            for code, display_name, description, severity in issue_rows
        ],
    )

    op.execute(
        """
        GRANT USAGE ON SCHEMA platform, integrations, agent_runner
        TO nexa_runtime, nexa_audit_retention;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA platform, integrations, agent_runner
        TO nexa_runtime;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA platform, integrations, agent_runner
        TO nexa_runtime;
        REVOKE UPDATE, DELETE ON platform.audit_events FROM nexa_runtime;
        GRANT SELECT, DELETE ON platform.audit_events TO nexa_audit_retention;
        REVOKE CREATE ON SCHEMA platform, integrations, agent_runner FROM nexa_runtime, nexa_audit_retention;

        ALTER DEFAULT PRIVILEGES FOR ROLE nexa_migrator IN SCHEMA platform, integrations, agent_runner
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nexa_runtime;
        ALTER DEFAULT PRIVILEGES FOR ROLE nexa_migrator IN SCHEMA platform, integrations, agent_runner
        GRANT USAGE, SELECT ON SEQUENCES TO nexa_runtime;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("The greenfield baseline is recovered by rolling forward, not by destructive downgrade.")

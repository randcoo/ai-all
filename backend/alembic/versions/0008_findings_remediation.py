"""add findings-driven remediation runs

Revision ID: 0008_findings_remediation
Revises: 0007_runtime_migration_guard
Create Date: 2026-12-01
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0008_findings_remediation"
down_revision: Union[str, Sequence[str], None] = "0007_runtime_migration_guard"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE agent_runner.review_jobs
        ADD COLUMN IF NOT EXISTS automation_created BOOLEAN NOT NULL DEFAULT false;

        CREATE TABLE IF NOT EXISTS agent_runner.remediation_runs (
            id UUID PRIMARY KEY,
            workspace_id UUID NOT NULL REFERENCES platform.workspaces(id) ON DELETE CASCADE,
            job_id UUID NOT NULL REFERENCES agent_runner.review_jobs(id) ON DELETE CASCADE,
            actor_user_id UUID NOT NULL REFERENCES platform.users(id),
            max_rounds SMALLINT NOT NULL DEFAULT 2,
            round_count SMALLINT NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            findings_snapshot JSONB,
            base_branch TEXT NOT NULL,
            source_head_sha TEXT NOT NULL,
            head_sha TEXT,
            branch_name TEXT,
            pr_number INTEGER,
            pr_url TEXT,
            required_checks JSONB,
            worker_name TEXT,
            lease_expires_at TIMESTAMPTZ,
            error TEXT,
            merged_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_remediation_runs_job_id UNIQUE (job_id),
            CONSTRAINT remediation_max_rounds_two CHECK (max_rounds = 2),
            CONSTRAINT remediation_round_count_bounded CHECK (round_count BETWEEN 0 AND 2),
            CONSTRAINT remediation_status_valid CHECK (status IN ('queued', 'running', 'awaiting_review', 'awaiting_checks', 'blocked', 'merged', 'failed')),
            CONSTRAINT remediation_pull_request_consistency CHECK ((pr_number IS NULL AND pr_url IS NULL) OR (pr_number > 0 AND pr_url IS NOT NULL)),
            CONSTRAINT remediation_source_head_format CHECK (source_head_sha ~ '^[0-9a-f]{40}$'),
            CONSTRAINT remediation_head_format CHECK (head_sha IS NULL OR head_sha ~ '^[0-9a-f]{40}$')
        );

        CREATE UNIQUE INDEX IF NOT EXISTS uq_remediation_runs_active_job
        ON agent_runner.remediation_runs (job_id)
        WHERE status <> 'merged' AND status <> 'failed';

        GRANT SELECT, INSERT, UPDATE, DELETE ON agent_runner.remediation_runs TO nexa_runtime;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("The greenfield baseline is recovered by rolling forward, not by destructive downgrade.")

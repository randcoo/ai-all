"""add review synthesis integrity constraints

Revision ID: 0004_review_synthesis_integrity
Revises: 0003_version_immutability
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0004_review_synthesis_integrity"
down_revision: Union[str, Sequence[str], None] = "0003_version_immutability"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE agent_runner.findings
        ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;

        ALTER TABLE agent_runner.review_synthesis_runs
        ADD COLUMN IF NOT EXISTS config_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb;

        CREATE TABLE IF NOT EXISTS agent_runner.review_finding_clusters (
            run_id UUID NOT NULL,
            cluster_id UUID NOT NULL,
            fingerprint TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (run_id, cluster_id),
            FOREIGN KEY (run_id) REFERENCES agent_runner.review_synthesis_runs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS agent_runner.review_finding_cluster_sources (
            run_id UUID NOT NULL,
            cluster_id UUID NOT NULL,
            task_finding_id UUID NOT NULL,
            PRIMARY KEY (run_id, cluster_id, task_finding_id),
            FOREIGN KEY (run_id, cluster_id)
                REFERENCES agent_runner.review_finding_clusters(run_id, cluster_id) ON DELETE CASCADE,
            FOREIGN KEY (task_finding_id) REFERENCES agent_runner.review_task_findings(id) ON DELETE CASCADE
        );

        CREATE UNIQUE INDEX IF NOT EXISTS uq_review_synthesis_runs_active_job
        ON agent_runner.review_synthesis_runs (job_id)
        WHERE status = 'running';

        CREATE OR REPLACE FUNCTION agent_runner.prevent_synthesis_snapshot_update()
        RETURNS trigger AS $$
        BEGIN
            IF (to_jsonb(NEW) - 'status' - 'output' - 'output_hash' - 'validation_result'
                - 'provider_retry_count' - 'repair_count' - 'usage' - 'raw_output'
                - 'error' - 'duration_ms' - 'finished_at' - 'updated_at')
               IS DISTINCT FROM
               (to_jsonb(OLD) - 'status' - 'output' - 'output_hash' - 'validation_result'
                - 'provider_retry_count' - 'repair_count' - 'usage' - 'raw_output'
                - 'error' - 'duration_ms' - 'finished_at' - 'updated_at') THEN
                RAISE EXCEPTION 'synthesis execution snapshot is immutable';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        GRANT SELECT, INSERT, UPDATE, DELETE ON
            agent_runner.review_finding_clusters,
            agent_runner.review_finding_cluster_sources
        TO nexa_runtime;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        REVOKE SELECT, INSERT, UPDATE, DELETE ON
            agent_runner.review_finding_clusters,
            agent_runner.review_finding_cluster_sources
        FROM nexa_runtime;

        DROP INDEX IF EXISTS agent_runner.uq_review_synthesis_runs_active_job;
        DROP TABLE IF EXISTS agent_runner.review_finding_cluster_sources;
        DROP TABLE IF EXISTS agent_runner.review_finding_clusters;
        ALTER TABLE agent_runner.findings DROP COLUMN IF EXISTS version;
        ALTER TABLE agent_runner.review_synthesis_runs DROP COLUMN IF EXISTS config_snapshot;
        """
    )

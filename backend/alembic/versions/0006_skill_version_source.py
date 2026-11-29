"""persist immutable skill version source identity

Revision ID: 0006_skill_version_source
Revises: 0005_audit_exports
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0006_skill_version_source"
down_revision: Union[str, Sequence[str], None] = "0005_audit_exports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE agent_runner.skill_bundle_versions
        ADD COLUMN IF NOT EXISTS source_type agent_runner.skill_source_type NOT NULL DEFAULT 'local';

        ALTER TABLE agent_runner.skill_bundle_versions
        ADD COLUMN IF NOT EXISTS source_uri TEXT;

        ALTER TABLE agent_runner.skill_bundle_versions
        DISABLE TRIGGER skill_bundle_version_immutable;

        UPDATE agent_runner.skill_bundle_versions AS version
        SET source_type = bundle.source_type,
            source_uri = bundle.source_uri
        FROM agent_runner.skill_bundles AS bundle
        WHERE version.bundle_id = bundle.id;

        ALTER TABLE agent_runner.skill_bundle_versions
        ENABLE TRIGGER skill_bundle_version_immutable;

        ALTER TABLE agent_runner.skill_bundle_versions
        ALTER COLUMN source_uri SET NOT NULL;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("Use rolling forward recovery for immutable skill version source identity")

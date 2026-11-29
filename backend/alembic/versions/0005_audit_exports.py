"""add durable audit exports

Revision ID: 0005_audit_exports
Revises: 0004_review_synthesis_integrity
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0005_audit_exports"
down_revision: Union[str, Sequence[str], None] = "0004_review_synthesis_integrity"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS platform.audit_exports (
            id UUID PRIMARY KEY,
            workspace_id UUID REFERENCES platform.workspaces(id) ON DELETE CASCADE,
            requested_by UUID REFERENCES platform.users(id) ON DELETE SET NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            filters JSONB NOT NULL,
            row_count INTEGER NOT NULL DEFAULT 0,
            content TEXT,
            error TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            completed_at TIMESTAMPTZ,
            CONSTRAINT ck_platform_audit_exports_status_valid
                CHECK (status IN ('pending', 'completed', 'failed')),
            CONSTRAINT ck_platform_audit_exports_row_count_non_negative
                CHECK (row_count >= 0)
        );

        CREATE INDEX IF NOT EXISTS ix_platform_audit_exports_workspace_created
        ON platform.audit_exports (workspace_id, created_at DESC, id DESC);

        CREATE INDEX IF NOT EXISTS ix_platform_audit_exports_status_created
        ON platform.audit_exports (status, created_at DESC);

        CREATE INDEX IF NOT EXISTS ix_audit_exports_requested_by_fk
        ON platform.audit_exports (requested_by);

        REVOKE UPDATE, DELETE ON platform.audit_exports FROM nexa_runtime;
        GRANT SELECT, INSERT ON platform.audit_exports TO nexa_runtime;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("Use rolling forward recovery for durable audit exports")

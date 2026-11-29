"""allow runtime workloads to verify the migration head

Revision ID: 0007_runtime_migration_guard
Revises: 0006_skill_version_source
Create Date: 2026-11-30
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0007_runtime_migration_guard"
down_revision: Union[str, Sequence[str], None] = "0006_skill_version_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("GRANT SELECT ON public.alembic_version TO nexa_runtime")


def downgrade() -> None:
    op.execute("REVOKE SELECT ON public.alembic_version FROM nexa_runtime")

"""allow prompt template lifecycle status updates

Revision ID: 0002_prompt_lifecycle
Revises: 0001_baseline
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0002_prompt_lifecycle"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_published_version_update()
        RETURNS trigger AS $$
        BEGIN
            IF OLD.status IN ('published', 'archived') THEN
                IF NEW.template_id IS DISTINCT FROM OLD.template_id
                   OR NEW.version IS DISTINCT FROM OLD.version
                   OR NEW.checksum IS DISTINCT FROM OLD.checksum
                   OR (NEW.manifest - 'status') IS DISTINCT FROM (OLD.manifest - 'status') THEN
                    RAISE EXCEPTION 'published or archived manifest content is immutable';
                END IF;
                IF OLD.status = 'published' AND NEW.status NOT IN ('published', 'archived') THEN
                    RAISE EXCEPTION 'published version can only transition to archived';
                END IF;
                IF OLD.status = 'archived' AND NEW.status <> 'archived' THEN
                    RAISE EXCEPTION 'archived version status is immutable';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )


def downgrade() -> None:
    raise NotImplementedError("Use rolling forward recovery for prompt lifecycle correction")

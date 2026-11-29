"""generalize published version immutability trigger

Revision ID: 0003_version_immutability
Revises: 0002_prompt_lifecycle
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0003_version_immutability"
down_revision: Union[str, Sequence[str], None] = "0002_prompt_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION agent_runner.prevent_published_version_update()
        RETURNS trigger AS $$
        BEGIN
            IF OLD.status IN ('published', 'archived') THEN
                IF (to_jsonb(NEW) - 'template_id' - 'bundle_id' - 'status' - 'manifest' - 'published_at' - 'archived_at')
                   IS DISTINCT FROM
                   (to_jsonb(OLD) - 'template_id' - 'bundle_id' - 'status' - 'manifest' - 'published_at' - 'archived_at') THEN
                    RAISE EXCEPTION 'published or archived manifest content is immutable';
                END IF;
                IF (NEW.manifest - 'status') IS DISTINCT FROM (OLD.manifest - 'status') THEN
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
    raise NotImplementedError("Use rolling forward recovery for version immutability correction")

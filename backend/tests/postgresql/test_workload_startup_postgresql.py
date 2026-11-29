import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.db.startup import require_current_migrations


def test_runtime_can_read_migration_head_without_ddl(migrated_database) -> None:
    engine = create_engine(migrated_database)
    try:
        with engine.connect() as connection:
            assert connection.execute(text(
                "SELECT has_table_privilege('nexa_runtime', 'public.alembic_version', 'SELECT')"
            )).scalar_one() is True
            assert connection.execute(text(
                "SELECT has_table_privilege('nexa_runtime', 'public.alembic_version', 'UPDATE')"
            )).scalar_one() is False
    finally:
        engine.dispose()

    runtime_url = make_url(os.environ["NEXA_TEST_POSTGRES_RUNTIME_URL"]).set(database="nexa_baseline_test")
    require_current_migrations(runtime_url.render_as_string(hide_password=False))

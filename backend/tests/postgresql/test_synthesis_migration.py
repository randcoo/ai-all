from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_synthesis_integrity_migration_can_roll_forward_after_downgrade(migrated_database) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", migrated_database)
    command.downgrade(config, "0003_version_immutability")
    engine = create_engine(migrated_database)
    try:
        assert "version" not in {column["name"] for column in inspect(engine).get_columns("findings", schema="agent_runner")}
        assert "review_finding_clusters" not in inspect(engine).get_table_names(schema="agent_runner")
    finally:
        engine.dispose()
    command.upgrade(config, "head")
    engine = create_engine(migrated_database)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM public.alembic_version")).scalar() == "0004_review_synthesis_integrity"
            assert connection.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'agent_runner' AND table_name = 'review_finding_clusters'")).scalar() == 1
    finally:
        engine.dispose()



def test_synthesis_integrity_migration(migrated_database) -> None:
    engine = create_engine(migrated_database)
    with engine.connect() as connection:
        revision = connection.execute(
            text("SELECT version_num FROM public.alembic_version")
        ).scalar()
        version = connection.execute(
            text("""
                SELECT is_nullable, column_default
                FROM information_schema.columns
                WHERE table_schema = 'agent_runner'
                  AND table_name = 'findings'
                  AND column_name = 'version'
            """)
        ).one()
        tables = set(connection.execute(
            text("""
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'agent_runner'
                  AND table_name IN (
                    'review_finding_clusters', 'review_finding_cluster_sources'
                  )
            """)
        ).scalars())
        active_index = connection.execute(
            text("""
                SELECT indexdef FROM pg_indexes
                WHERE schemaname = 'agent_runner'
                  AND indexname = 'uq_review_synthesis_runs_active_job'
            """)
        ).scalar()
        config_snapshot = connection.execute(
            text("""
                SELECT is_nullable FROM information_schema.columns
                WHERE table_schema = 'agent_runner'
                  AND table_name = 'review_synthesis_runs'
                  AND column_name = 'config_snapshot'
            """)
        ).scalar()
        runtime_cluster_insert = connection.execute(
            text("SELECT has_table_privilege('nexa_runtime', 'agent_runner.review_finding_clusters', 'INSERT')")
        ).scalar()
        runtime_cluster_source_delete = connection.execute(
            text("SELECT has_table_privilege('nexa_runtime', 'agent_runner.review_finding_cluster_sources', 'DELETE')")
        ).scalar()
    assert revision == "0004_review_synthesis_integrity"
    assert version[0] == "NO"
    assert "1" in version[1]
    assert tables == {"review_finding_clusters", "review_finding_cluster_sources"}
    assert "UNIQUE" in active_index
    assert "status = 'running'" in active_index
    assert config_snapshot == "NO"
    assert runtime_cluster_insert is True
    assert runtime_cluster_source_delete is True
    engine.dispose()

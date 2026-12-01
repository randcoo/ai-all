from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from app.db.startup import expected_heads


def test_audit_export_migration_and_role_boundaries(migrated_database) -> None:
    engine = create_engine(migrated_database)
    try:
        inspector = inspect(engine)
        assert "audit_exports" in inspector.get_table_names(schema="platform")
        columns = {column["name"] for column in inspector.get_columns("audit_exports", schema="platform")}
        assert {
            "id", "workspace_id", "requested_by", "status", "filters", "row_count",
            "content", "error", "created_at", "completed_at",
        } <= columns
        with engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
            privileges = {
                role: {
                    grant: connection.execute(text(
                        "SELECT has_table_privilege(:role, 'platform.audit_exports', :grant)"
                    ), {"role": role, "grant": grant}).scalar()
                    for grant in ("SELECT", "INSERT", "UPDATE", "DELETE")
                }
                for role in ("nexa_runtime", "nexa_audit_retention")
            }
        assert revision in expected_heads()
        assert privileges["nexa_runtime"] == {"SELECT": True, "INSERT": True, "UPDATE": False, "DELETE": False}
        assert privileges["nexa_audit_retention"] == {"SELECT": False, "INSERT": False, "UPDATE": False, "DELETE": False}
    finally:
        engine.dispose()


def test_audit_export_roll_forward_from_0004(migrated_database) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", migrated_database)
    engine = create_engine(migrated_database)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE platform.audit_exports"))
        connection.execute(text("UPDATE public.alembic_version SET version_num = '0004_review_synthesis_integrity'"))
    engine.dispose()

    command.upgrade(config, "head")

    engine = create_engine(migrated_database)
    try:
        assert "audit_exports" in inspect(engine).get_table_names(schema="platform")
        with engine.connect() as connection:
            assert connection.execute(text("SELECT version_num FROM public.alembic_version")).scalar() in expected_heads()
    finally:
        engine.dispose()

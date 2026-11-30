import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


ADMIN_URL = os.getenv("NEXA_TEST_POSTGRES_ADMIN_URL", "")
MIGRATOR_URL = os.getenv("NEXA_TEST_POSTGRES_MIGRATOR_URL", "")
RUNTIME_URL = os.getenv("NEXA_TEST_POSTGRES_RUNTIME_URL", "")
RETENTION_URL = os.getenv("NEXA_TEST_POSTGRES_RETENTION_URL", "")
pytestmark = pytest.mark.skipif(
    not all((ADMIN_URL, MIGRATOR_URL, RUNTIME_URL, RETENTION_URL)),
    reason="PostgreSQL integration URLs are not configured",
)


@pytest.fixture(scope="session")
def migrated_database():
    if not all((ADMIN_URL, MIGRATOR_URL, RUNTIME_URL, RETENTION_URL)):
        pytest.skip("PostgreSQL integration URLs are not configured")
    database_name = "nexa_baseline_test"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    migrator_url = make_url(MIGRATOR_URL).set(database=database_name)
    with admin.connect() as connection:
        connection.execute(
            text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name"),
            {"name": database_name},
        )
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
        connection.execute(text(f'CREATE DATABASE "{database_name}"'))
        connection.execute(text(f'GRANT CONNECT ON DATABASE "{database_name}" TO nexa_runtime, nexa_audit_retention'))
        connection.execute(text(f'GRANT CREATE ON DATABASE "{database_name}" TO nexa_migrator'))
        connection.commit()

    database_admin = create_engine(make_url(ADMIN_URL).set(database=database_name), isolation_level="AUTOCOMMIT")
    with database_admin.connect() as connection:
        connection.execute(text("GRANT CREATE ON SCHEMA public TO nexa_migrator"))
        connection.commit()
    database_admin.dispose()

    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", migrator_url.render_as_string(hide_password=False))
    command.upgrade(config, "head")

    yield str(migrator_url.render_as_string(hide_password=False))

    with admin.connect() as connection:
        connection.execute(
            text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :name"),
            {"name": database_name},
        )
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database_name}"'))
    admin.dispose()


@pytest.fixture
def enable_execution_gates(migrated_database):
    from app.modules.settings.service import SettingsService

    engine = create_engine(migrated_database)
    settings = SettingsService(engine)
    master = settings.resolve_setting("platform.feature.agent_runner.enabled", None, "owner")
    settings.update_setting(
        "global", None, "platform.feature.agent_runner.enabled", True,
        master["etag"], "owner",
    )
    for code in ("agent_runner.review.enabled", "agent_runner.synthesis.enabled"):
        state = settings.resolve_flag(code, None, "owner")
        settings.set_flag("global", None, code, True, "execution test", state["etag"], "owner")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_configuration_state(migrated_database):
    engine = create_engine(migrated_database)

    def clean() -> None:
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM platform.settings"))
            connection.execute(text("DELETE FROM platform.feature_flags"))

    clean()
    yield
    clean()
    engine.dispose()

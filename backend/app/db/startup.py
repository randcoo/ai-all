from pathlib import Path
import os

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text


class MigrationStateError(RuntimeError):
    pass


def expected_heads() -> set[str]:
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    return set(ScriptDirectory.from_config(config).get_heads())


def require_current_migrations(database_url: str) -> None:
    if not database_url:
        raise MigrationStateError("DATABASE_URL is required")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            revisions = set(connection.execute(text("SELECT version_num FROM public.alembic_version")).scalars())
    finally:
        engine.dispose()
    if revisions != expected_heads():
        raise MigrationStateError("Database migrations do not match the image")


def main() -> None:
    require_current_migrations(os.environ.get("DATABASE_URL", ""))


if __name__ == "__main__":
    main()

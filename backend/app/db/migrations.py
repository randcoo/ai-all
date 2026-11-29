from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.engine import Connection


MIGRATION_LOCK_NAMESPACE = 0x4E455841
MIGRATION_LOCK_ID = 1


@contextmanager
def migration_lock(connection: Connection):
    connection.execute(
        text("SELECT pg_advisory_xact_lock(:namespace, :lock_id)"),
        {"namespace": MIGRATION_LOCK_NAMESPACE, "lock_id": MIGRATION_LOCK_ID},
    )
    yield

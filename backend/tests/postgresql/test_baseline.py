import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.inspection import inspect

from app.db import schema as domain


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

    database_admin_url = make_url(ADMIN_URL).set(database=database_name)
    database_admin = create_engine(database_admin_url, isolation_level="AUTOCOMMIT")
    with database_admin.connect() as connection:
        connection.execute(text('GRANT CREATE ON SCHEMA public TO nexa_migrator'))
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


def test_baseline_creates_canonical_schemas_tables_and_seeds(migrated_database) -> None:
    engine = create_engine(migrated_database)
    inspector = inspect(engine)

    assert {"platform", "integrations", "agent_runner"} <= set(inspector.get_schema_names())
    assert {"users", "workspaces", "settings", "audit_events"} <= set(
        inspector.get_table_names(schema="platform")
    )
    assert {"provider_catalog", "provider_credentials", "github_installations"} <= set(
        inspector.get_table_names(schema="integrations")
    )
    assert {
        "review_jobs",
        "review_tasks",
        "review_task_findings",
        "review_synthesis_runs",
        "findings",
        "prompt_template_versions",
        "skill_bundle_versions",
    } <= set(inspector.get_table_names(schema="agent_runner"))

    with engine.connect() as connection:
        providers = set(connection.execute(text("SELECT code FROM integrations.provider_catalog")).scalars())
        issue_codes = set(connection.execute(text("SELECT code FROM agent_runner.issue_catalog")).scalars())

    assert providers == {"qoder", "codex"}
    assert {
        "correctness",
        "security",
        "tests",
        "error_handling",
        "performance",
        "maintainability",
        "documentation",
        "other",
    } <= issue_codes
    engine.dispose()


def _seed_execution_graph(engine) -> dict[str, str]:
    ids = {name: str(uuid4()) for name in (
        "workspace", "user", "enterprise", "repository", "job", "credential",
        "model", "prompt_template", "prompt_version", "worker_profile",
        "plan", "plan_item", "task",
    )}
    checksum = "sha256:" + "a" * 64
    manifest = {
        "kind": "PromptTemplate",
        "schema_version": 1,
        "key": "test-review",
        "version": 1,
        "status": "published",
        "variables": {},
        "content": "Review the diff.",
    }
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(id=ids["workspace"], slug=f"test-{ids['workspace']}", name="Test"))
        connection.execute(insert(domain.users).values(id=ids["user"], email=f"test-{ids['user']}@example.com", display_name="Test"))
        connection.execute(insert(domain.github_enterprise_instances).values(id=ids["enterprise"], host=f"github-{ids['enterprise']}.example.com", display_name="GHES"))
        connection.execute(insert(domain.repositories).values(
            id=ids["repository"], workspace_id=ids["workspace"], enterprise_instance_id=ids["enterprise"],
            github_repo_id=1, owner="example", name="repository", full_name="example/repository",
            default_branch="main", access_mode="read_only",
        ))
        connection.execute(insert(domain.review_jobs).values(
            id=ids["job"], workspace_id=ids["workspace"], repository_id=ids["repository"],
            pr_number=1, base_branch="main", head_sha="a" * 40, mode="standard", source="api",
            status="queued", request_snapshot={}, config_snapshot={},
        ))
        connection.execute(insert(domain.provider_credentials).values(
            id=ids["credential"], user_id=ids["user"], provider_code="qoder", version=1,
            ciphertext=b"ciphertext", nonce=b"nonce", wrapped_dek=b"wrapped", kek_ref="local",
            kek_version="1", kek_material_id="material", aead="AES-256-GCM", format_version=1,
            dek_id=uuid4(), status="active",
        ))
        connection.execute(insert(domain.model_profiles).values(
            id=ids["model"], workspace_id=ids["workspace"], provider_code="qoder", name="test", model_id="test-model",
        ))
        connection.execute(insert(domain.prompt_templates).values(
            id=ids["prompt_template"], workspace_id=ids["workspace"], key="test-review", name="Test", description="Test",
        ))
        connection.execute(insert(domain.prompt_template_versions).values(
            id=ids["prompt_version"], template_id=ids["prompt_template"], version=1,
            status="published", manifest=manifest, checksum=checksum,
        ))
        connection.execute(insert(domain.worker_profiles).values(
            id=ids["worker_profile"], workspace_id=ids["workspace"], name="Test",
            default_model_profile_id=ids["model"], default_prompt_version_id=ids["prompt_version"],
        ))
        connection.execute(insert(domain.review_plans).values(
            id=ids["plan"], workspace_id=ids["workspace"], key="test-plan", name="Test", description="Test",
        ))
        connection.execute(insert(domain.review_plan_items).values(
            id=ids["plan_item"], plan_id=ids["plan"], role="correctness", order=1,
            worker_profile_id=ids["worker_profile"], model_profile_id=ids["model"],
            prompt_version_id=ids["prompt_version"],
        ))
        connection.execute(insert(domain.review_tasks).values(
            id=ids["task"], job_id=ids["job"], plan_item_id=ids["plan_item"], role="correctness", order=1,
            worker_profile_id=ids["worker_profile"], model_profile_id=ids["model"], provider_code="qoder",
            provider_credential_id=ids["credential"], credential_version=1, credential_kek_version="1",
            credential_status_snapshot="active", credential_owner_user_id=ids["user"],
            prompt_version_id=ids["prompt_version"], prompt_snapshot={"manifest": manifest},
            prompt_checksum=checksum, config_snapshot={},
        ))
    return ids


def test_invalid_foreign_key_is_rejected(migrated_database) -> None:
    engine = create_engine(migrated_database)
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(insert(domain.user_identities).values(
                id=uuid4(), user_id=uuid4(), provider="local", subject="missing-user",
            ))
    engine.dispose()


def test_published_versions_are_unique_and_immutable(migrated_database) -> None:
    engine = create_engine(migrated_database)
    ids = _seed_execution_graph(engine)
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(insert(domain.prompt_template_versions).values(
                id=uuid4(), template_id=ids["prompt_template"], version=2, status="published",
                manifest={
                    "kind": "PromptTemplate", "schema_version": 1, "key": "test-review",
                    "version": 2, "status": "published", "variables": {}, "content": "Changed",
                },
                checksum="sha256:" + "b" * 64,
            ))
    with pytest.raises(DBAPIError, match="immutable"):
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE agent_runner.prompt_template_versions SET manifest = jsonb_set(manifest, '{content}', '\"Changed\"') WHERE id = :id"
            ), {"id": ids["prompt_version"]})
    engine.dispose()


def test_execution_snapshots_are_immutable_and_synthesis_is_single_running(migrated_database) -> None:
    engine = create_engine(migrated_database)
    ids = _seed_execution_graph(engine)
    with pytest.raises(DBAPIError, match="immutable"):
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE agent_runner.review_tasks SET config_snapshot = jsonb_build_object('changed', true) WHERE id = :id"
            ), {"id": ids["task"]})
    with pytest.raises(DBAPIError, match="immutable"):
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE agent_runner.review_jobs SET config_snapshot = jsonb_build_object('changed', true) WHERE id = :id"
            ), {"id": ids["job"]})

    synthesis_values = dict(
        job_id=ids["job"], attempt_number=1, provider_code="qoder", model_profile_id=ids["model"],
        provider_credential_id=ids["credential"], credential_version=1, credential_kek_version="1",
        credential_status_snapshot="active", credential_owner_user_id=ids["user"],
        prompt_version_id=ids["prompt_version"], contract_version=1, status="running", input_snapshot={},
    )
    with engine.begin() as connection:
        connection.execute(insert(domain.review_synthesis_runs).values(id=uuid4(), **synthesis_values))
    with pytest.raises(IntegrityError):
        with engine.begin() as connection:
            connection.execute(insert(domain.review_synthesis_runs).values(id=uuid4(), **{**synthesis_values, "attempt_number": 2}))
    engine.dispose()


def test_role_privileges_and_audit_retention_boundary(migrated_database) -> None:
    runtime_url = make_url(RUNTIME_URL).set(database="nexa_baseline_test")
    retention_url = make_url(RETENTION_URL).set(database="nexa_baseline_test")
    runtime = create_engine(runtime_url)
    retention = create_engine(retention_url)

    with pytest.raises(DBAPIError, match="permission denied"):
        with runtime.begin() as connection:
            connection.execute(text("CREATE TABLE public.runtime_forbidden (id integer)"))
    with pytest.raises(DBAPIError, match="permission denied"):
        with retention.begin() as connection:
            connection.execute(text("UPDATE platform.workspaces SET name = name WHERE false"))

    audit_id = uuid4()
    with runtime.begin() as connection:
        connection.execute(insert(domain.audit_events).values(
            id=audit_id, actor_type="system", auth_method="system", request_id="request-1",
            action="test.event", target_type="test", target_id="1",
        ))
    with pytest.raises(DBAPIError, match="permission denied"):
        with runtime.begin() as connection:
            connection.execute(text("UPDATE platform.audit_events SET action = 'changed' WHERE id = :id"), {"id": audit_id})
    with retention.begin() as connection:
        connection.execute(text("DELETE FROM platform.audit_events WHERE id = :id"), {"id": audit_id})
    runtime.dispose()
    retention.dispose()


def test_baseline_verification_detects_schema_drift(migrated_database) -> None:
    from app.db.verify import BaselineVerificationError, verify_baseline

    engine = create_engine(migrated_database)
    with engine.connect() as connection:
        report = verify_baseline(connection)
        assert report["valid"] is True
        assert report["table_count"] == 45
        connection.commit()
        transaction = connection.begin()
        connection.execute(text("DROP INDEX agent_runner.ix_agent_task_finding_fingerprint"))
        with pytest.raises(BaselineVerificationError, match="missing index"):
            verify_baseline(connection)
        transaction.rollback()
    engine.dispose()


def test_migration_advisory_lock_serializes_connections(migrated_database) -> None:
    from app.db.migrations import MIGRATION_LOCK_ID, MIGRATION_LOCK_NAMESPACE, migration_lock

    engine = create_engine(migrated_database)
    lock_sql = text("SELECT pg_try_advisory_xact_lock(:namespace, :lock_id)")
    params = {"namespace": MIGRATION_LOCK_NAMESPACE, "lock_id": MIGRATION_LOCK_ID}
    with engine.connect() as first, engine.connect() as second:
        with first.begin():
            with migration_lock(first):
                assert second.execute(lock_sql, params).scalar() is False
                second.rollback()
        with second.begin():
            assert second.execute(lock_sql, params).scalar() is True
    engine.dispose()


def test_baseline_downgrade_is_non_destructive(migrated_database) -> None:
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", migrated_database)
    with pytest.raises(NotImplementedError, match="rolling forward"):
        command.downgrade(config, "base")

    engine = create_engine(migrated_database)
    assert "review_jobs" in inspect(engine).get_table_names(schema="agent_runner")
    engine.dispose()

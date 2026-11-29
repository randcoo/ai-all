import argparse
import json
import os
from collections.abc import Mapping

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

from app.db.schema import metadata


EXPECTED_SCHEMAS = {"platform", "integrations", "agent_runner"}
EXPECTED_ENUMS = {
    "platform": {"workspace_role", "user_status", "workspace_status", "setting_scope", "actor_type", "audit_security_class"},
    "integrations": {"credential_status", "github_installation_status", "github_access_mode", "github_connection_status"},
    "agent_runner": {
        "review_mode", "review_source", "review_job_status", "review_task_status", "synthesis_status",
        "review_status", "finding_severity", "finding_side", "finding_status", "version_status",
        "skill_source_type", "attempt_status", "error_class",
    },
}
EXPECTED_PROVIDERS = {"qoder", "codex"}
EXPECTED_ISSUES = {
    "correctness", "security", "tests", "error_handling", "performance",
    "maintainability", "documentation", "other",
}
EXPECTED_REVISION = "0007_runtime_migration_guard"


class BaselineVerificationError(RuntimeError):
    pass


def verify_baseline(connection: Connection) -> dict:
    inspector = inspect(connection)
    errors: list[str] = []

    schemas = set(inspector.get_schema_names())
    for schema in sorted(EXPECTED_SCHEMAS - schemas):
        errors.append(f"missing schema: {schema}")

    table_count = 0
    for table in metadata.tables.values():
        if table.schema not in EXPECTED_SCHEMAS:
            continue
        actual_tables = set(inspector.get_table_names(schema=table.schema))
        if table.name not in actual_tables:
            errors.append(f"missing table: {table.schema}.{table.name}")
        else:
            table_count += 1

    for schema, expected in EXPECTED_ENUMS.items():
        actual = {
            row[0]
            for row in connection.execute(text(
                "SELECT t.typname FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace "
                "WHERE n.nspname = :schema AND t.typtype = 'e'"
            ), {"schema": schema})
        }
        for name in sorted(expected - actual):
            errors.append(f"missing enum: {schema}.{name}")

    expected_indexes = {
        (index.table.schema, index.name)
        for table in metadata.tables.values()
        for index in table.indexes
        if index.table.schema in EXPECTED_SCHEMAS and index.name is not None
    }
    actual_indexes = set(connection.execute(text(
        "SELECT schemaname, indexname FROM pg_indexes "
        "WHERE schemaname IN ('platform', 'integrations', 'agent_runner')"
    )).all())
    for schema, name in sorted(expected_indexes - actual_indexes):
        errors.append(f"missing index: {schema}.{name}")

    providers = set(connection.execute(text("SELECT code FROM integrations.provider_catalog")).scalars())
    if providers != EXPECTED_PROVIDERS:
        errors.append(f"unexpected Provider seed set: {sorted(providers)}")
    issues = set(connection.execute(text("SELECT code FROM agent_runner.issue_catalog")).scalars())
    if not EXPECTED_ISSUES <= issues:
        errors.append(f"missing Issue Catalog seeds: {sorted(EXPECTED_ISSUES - issues)}")

    revision = connection.execute(text("SELECT version_num FROM public.alembic_version")).scalar()
    if revision != EXPECTED_REVISION:
        errors.append(f"unexpected Alembic revision: {revision}")

    privilege_checks = {
        "runtime schema CREATE": ("nexa_runtime", "platform", "CREATE", False),
        "runtime audit INSERT": ("nexa_runtime", "platform.audit_events", "INSERT", True),
        "runtime audit SELECT": ("nexa_runtime", "platform.audit_events", "SELECT", True),
        "runtime audit UPDATE": ("nexa_runtime", "platform.audit_events", "UPDATE", False),
        "runtime audit DELETE": ("nexa_runtime", "platform.audit_events", "DELETE", False),
        "retention audit DELETE": ("nexa_audit_retention", "platform.audit_events", "DELETE", True),
        "retention audit UPDATE": ("nexa_audit_retention", "platform.audit_events", "UPDATE", False),
        "runtime audit export INSERT": ("nexa_runtime", "platform.audit_exports", "INSERT", True),
        "runtime audit export SELECT": ("nexa_runtime", "platform.audit_exports", "SELECT", True),
        "runtime audit export DELETE": ("nexa_runtime", "platform.audit_exports", "DELETE", False),
        "retention audit export DELETE": ("nexa_audit_retention", "platform.audit_exports", "DELETE", False),
    }
    privileges: dict[str, bool] = {}
    for label, (role, target, privilege, expected) in privilege_checks.items():
        if target in EXPECTED_SCHEMAS:
            query = text("SELECT has_schema_privilege(:role, :target, :privilege)")
        else:
            query = text("SELECT has_table_privilege(:role, :target, :privilege)")
        actual = bool(connection.execute(query, {"role": role, "target": target, "privilege": privilege}).scalar())
        privileges[label] = actual
        if actual is not expected:
            errors.append(f"privilege mismatch: {label} expected {expected}, got {actual}")

    report: Mapping = {
        "valid": not errors,
        "revision": revision,
        "schemas": sorted(schemas & EXPECTED_SCHEMAS),
        "table_count": table_count,
        "enum_count": sum(len(names) for names in EXPECTED_ENUMS.values()),
        "index_count": len(expected_indexes & actual_indexes),
        "provider_seeds": sorted(providers),
        "issue_seed_count": len(issues),
        "privileges": privileges,
        "errors": errors,
    }
    if errors:
        raise BaselineVerificationError("; ".join(errors))
    return dict(report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify the Nexa PostgreSQL baseline")
    parser.add_argument("--json", action="store_true", help="Print the verification report as JSON")
    args = parser.parse_args()
    url = os.getenv("MIGRATOR_DATABASE_URL") or os.getenv("DATABASE_URL")
    if not url:
        raise SystemExit("MIGRATOR_DATABASE_URL or DATABASE_URL must be set")
    from sqlalchemy import create_engine

    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            report = verify_baseline(connection)
    finally:
        engine.dispose()
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(f"PostgreSQL baseline valid at revision {report['revision']} ({report['table_count']} tables).")


if __name__ == "__main__":
    main()

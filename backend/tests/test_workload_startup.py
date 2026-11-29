from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.db.startup import MigrationStateError, require_current_migrations


class FakeResult:
    def __init__(self, revisions):
        self.revisions = revisions

    def fetchall(self):
        return [(revision,) for revision in self.revisions]

    def scalars(self):
        return self.revisions


class FakeConnection:
    def __init__(self, revisions):
        self.revisions = revisions

    def execute(self, statement):
        assert "alembic_version" in str(statement)
        return FakeResult(self.revisions)


class FakeEngine:
    def __init__(self, revisions):
        self.revisions = revisions
        self.disposed = False

    def connect(self):
        return self

    def __enter__(self):
        return FakeConnection(self.revisions)

    def __exit__(self, *args):
        return None

    def dispose(self):
        self.disposed = True


def test_startup_guard_accepts_current_head(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = FakeEngine(["0007_runtime_migration_guard"])
    monkeypatch.setattr("app.db.startup.create_engine", lambda url: engine)
    monkeypatch.setattr("app.db.startup.expected_heads", lambda: {"0007_runtime_migration_guard"})

    require_current_migrations("postgresql://runtime@db/nexa")

    assert engine.disposed


def test_startup_guard_rejects_missing_or_multiple_heads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.db.startup.expected_heads", lambda: {"0007_runtime_migration_guard"})
    for revisions in ([], ["0005_audit_exports"], ["0005_audit_exports", "0007_runtime_migration_guard"]):
        engine = FakeEngine(revisions)
        monkeypatch.setattr("app.db.startup.create_engine", lambda url, current=engine: current)
        with pytest.raises(MigrationStateError):
            require_current_migrations("postgresql://runtime@db/nexa")
        assert engine.disposed


def test_postgres_lifespan_does_not_touch_legacy_sqlite(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(main, "DATABASE_URL", "postgresql://runtime@db/nexa")
    monkeypatch.setattr(main, "WORKER_ENABLED", True)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", True)

    def forbidden():
        raise AssertionError("PostgreSQL startup must not initialize or start legacy SQLite workers")

    monkeypatch.setattr(main, "init_db", forbidden)
    monkeypatch.setattr(main, "requeue_running_jobs", forbidden)
    monkeypatch.setattr(main, "recover_interrupted_publications", forbidden)
    monkeypatch.setattr(main, "start_workers", forbidden)
    monkeypatch.setattr(main, "start_poller", forbidden)

    with TestClient(main.app) as client:
        assert client.get("/healthz").status_code == 200


def test_manifest_defines_role_separated_postgresql_workloads() -> None:
    import yaml

    path = Path(__file__).resolve().parents[2] / "k8s" / "k8s.yaml"
    migration_path = path.with_name("migration.yaml")
    documents = [document for document in yaml.safe_load_all(path.read_text()) if document]
    migration_documents = [document for document in yaml.safe_load_all(migration_path.read_text()) if document]
    workloads = {
        (document["kind"], document["metadata"]["name"]): document
        for document in [*documents, *migration_documents]
        if document["kind"] in {"Deployment", "Job"}
    }
    assert workloads[("Job", "nexa-migration")]["spec"]["backoffLimit"] == 0
    assert workloads[("Deployment", "nexa-api")]["spec"]["replicas"] == 1
    assert workloads[("Deployment", "nexa-reviewer")]["spec"]["replicas"] == 2
    assert workloads[("Deployment", "nexa-publisher")]["spec"]["replicas"] == 1

    source = path.read_text()
    assert "SQLITE" not in source
    assert "SYS_ADMIN" not in source
    assert "Unconfined" not in source
    for workload in workloads.values():
        pod = workload["spec"]["template"]["spec"]
        assert pod["automountServiceAccountToken"] is False
        assert pod["securityContext"]["runAsNonRoot"] is True
        assert pod["securityContext"]["runAsUser"] == 10001
        for container in pod["containers"] + pod.get("initContainers", []):
            assert container["securityContext"]["allowPrivilegeEscalation"] is False
            assert container["securityContext"]["capabilities"]["drop"] == ["ALL"]
            assert container["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"

    migration = workloads[("Job", "nexa-migration")]["spec"]["template"]["spec"]["containers"][0]
    assert migration["args"] == ["upgrade", "head"]
    assert any("MIGRATOR_DATABASE_URL" == env["name"] for env in migration["env"])
    reviewer = workloads[("Deployment", "nexa-reviewer")]["spec"]["template"]["spec"]["containers"][0]
    assert reviewer["command"] == ["python", "-m", "app.modules.agent_runner.reviewer_runner"]
    publisher = workloads[("Deployment", "nexa-publisher")]["spec"]["template"]["spec"]["containers"][0]
    assert publisher["command"] == ["python", "-m", "app.modules.agent_runner.publisher_runner"]
    for name in ("nexa-api", "nexa-reviewer", "nexa-publisher"):
        pod = workloads[("Deployment", name)]["spec"]["template"]["spec"]
        env_names = {env["name"] for container in pod["containers"] for env in container.get("env", [])}
        assert "MIGRATOR_DATABASE_URL" not in env_names
        assert pod["initContainers"][0]["command"] == ["python", "-m", "app.db.startup"]

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.settings.definitions import REGISTRY
from app.modules.settings.errors import SettingsError
from app.modules.settings.service import (
    EXECUTION_GATE_LOCK_ID,
    EXECUTION_GATE_LOCK_NAMESPACE,
    SettingsService,
)
from app.modules.settings.validation import validate_value


MASTER_KEY = "platform.feature.agent_runner.enabled"
REVIEW_FLAG = "agent_runner.review.enabled"
SYNTHESIS_FLAG = "agent_runner.synthesis.enabled"


class FeatureGateError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


class FeatureGateService:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.settings = SettingsService(engine)

    @staticmethod
    def lock(connection: Connection) -> None:
        connection.execute(text(
            "SELECT pg_advisory_xact_lock(:namespace, :lock_id)"
        ), {"namespace": EXECUTION_GATE_LOCK_NAMESPACE, "lock_id": EXECUTION_GATE_LOCK_ID})

    def _master(self, connection: Connection) -> dict[str, Any]:
        definition = REGISTRY.get_setting(MASTER_KEY, "global")
        row = connection.execute(select(domain.settings).where(
            domain.settings.c.scope == "global",
            domain.settings.c.key == MASTER_KEY,
        )).mappings().first()
        if row is None:
            return {"effective_value": definition.default, "source": "default", "schema_version": definition.schema_version}
        if row["schema_version"] != definition.schema_version:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable")
        try:
            value = validate_value(definition, row["value"])
        except SettingsError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc
        return {"effective_value": value, "source": "global", "schema_version": row["schema_version"]}

    def _flag(self, connection: Connection, code: str, workspace_id: str | None) -> dict[str, Any]:
        definition = REGISTRY.get_flag(code)
        if workspace_id and connection.execute(
            select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)
        ).first() is None:
            raise FeatureGateError(404, "feature_gates.workspace_not_found", "Workspace not found")
        row = None
        source = "default"
        if workspace_id:
            row = connection.execute(select(domain.feature_flags).where(
                domain.feature_flags.c.scope == "workspace",
                domain.feature_flags.c.workspace_id == workspace_id,
                domain.feature_flags.c.code == code,
            )).mappings().first()
            if row is not None:
                source = "workspace"
        if row is None:
            row = connection.execute(select(domain.feature_flags).where(
                domain.feature_flags.c.scope == "global",
                domain.feature_flags.c.code == code,
            )).mappings().first()
            if row is not None:
                source = "global"
        return {
            "effective_value": row["enabled"] if row is not None else definition.default,
            "source": source,
            "schema_version": definition.schema_version,
        }

    def _snapshot(self, connection: Connection, workspace_id: str) -> dict[str, dict[str, Any]]:
        return {
            MASTER_KEY: self._master(connection),
            REVIEW_FLAG: self._flag(connection, REVIEW_FLAG, workspace_id),
            SYNTHESIS_FLAG: self._flag(connection, SYNTHESIS_FLAG, workspace_id),
        }

    def review_snapshot(self, workspace_id: str, *, lock: bool = True) -> dict[str, dict[str, Any]]:
        try:
            with self.engine.connect() as connection:
                if lock:
                    self.lock(connection)
                return self._snapshot(connection, workspace_id)
        except FeatureGateError:
            raise
        except SQLAlchemyError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

    def require_module(self) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                self.lock(connection)
                state = self._master(connection)
        except FeatureGateError:
            raise
        except SQLAlchemyError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc
        if state["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.module_disabled", "Agent Runner module is disabled")
        return state

    @staticmethod
    def _check_review(snapshot: dict[str, dict[str, Any]]) -> None:
        if snapshot[REVIEW_FLAG]["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.review_disabled", "Review execution is disabled")
        if snapshot[MASTER_KEY]["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.module_disabled", "Agent Runner module is disabled")

    @staticmethod
    def _check_synthesis(snapshot: dict[str, dict[str, Any]]) -> None:
        if snapshot[SYNTHESIS_FLAG]["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.synthesis_disabled", "Strong-model Synthesis is disabled")
        if snapshot[MASTER_KEY]["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.module_disabled", "Agent Runner module is disabled")

    def require_review(self, workspace_id: str) -> dict[str, Any]:
        snapshot = self.review_snapshot(workspace_id)
        self._check_review(snapshot)
        return snapshot[REVIEW_FLAG]

    def require_synthesis(self, workspace_id: str) -> dict[str, Any]:
        snapshot = self.review_snapshot(workspace_id)
        self._check_synthesis(snapshot)
        return snapshot[SYNTHESIS_FLAG]

    def claimable_workspace_ids(
        self, *, connection: Connection | None = None
    ) -> list[Any]:
        if connection is not None:
            return self._claimable_workspace_ids(connection)
        try:
            with self.engine.connect() as current:
                self.lock(current)
                return self._claimable_workspace_ids(current)
        except FeatureGateError:
            raise
        except SQLAlchemyError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

    def _claimable_workspace_ids(self, connection: Connection) -> list[Any]:
        if self._master(connection)["effective_value"] is not True:
            return []
        global_review = self._flag(connection, REVIEW_FLAG, None)
        statement = select(domain.workspaces.c.id)
        overrides = select(domain.feature_flags.c.workspace_id).where(
            domain.feature_flags.c.scope == "workspace",
            domain.feature_flags.c.code == REVIEW_FLAG,
            domain.feature_flags.c.enabled.is_(not global_review["effective_value"]),
        )
        if global_review["effective_value"] is True:
            statement = statement.where(domain.workspaces.c.id.not_in(overrides))
        else:
            statement = statement.where(domain.workspaces.c.id.in_(overrides))
        return list(connection.execute(statement).scalars())

    @contextmanager
    def execution_guard(
        self, workspace_id: str | None = None, *, require_review: bool = False
    ) -> Iterator[dict[str, dict[str, Any]] | None]:
        try:
            with self.engine.connect() as connection:
                connection.execute(text(
                    "SELECT pg_advisory_lock(:namespace, :lock_id)"
                ), {"namespace": EXECUTION_GATE_LOCK_NAMESPACE, "lock_id": EXECUTION_GATE_LOCK_ID})
                connection.commit()
                try:
                    snapshot = self._snapshot(connection, workspace_id) if workspace_id else None
                    if require_review:
                        if snapshot is None:
                            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable")
                        self._check_review(snapshot)
                    yield snapshot
                finally:
                    connection.execute(text(
                        "SELECT pg_advisory_unlock(:namespace, :lock_id)"
                    ), {"namespace": EXECUTION_GATE_LOCK_NAMESPACE, "lock_id": EXECUTION_GATE_LOCK_ID})
                    connection.commit()
        except FeatureGateError:
            raise
        except SQLAlchemyError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

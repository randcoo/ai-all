from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.settings.errors import SettingsError
from app.modules.settings.service import SettingsService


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

    def _setting(self) -> dict[str, Any]:
        try:
            return self.settings.resolve_setting(MASTER_KEY, None, "member")
        except SettingsError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

    def _flag(self, code: str, workspace_id: str | None = None) -> dict[str, Any]:
        try:
            return self.settings.resolve_flag(code, workspace_id, "member")
        except SettingsError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

    def require_module(self) -> dict[str, Any]:
        state = self._setting()
        if state["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.module_disabled", "Agent Runner module is disabled")
        return state

    def require_review(self, workspace_id: str) -> dict[str, Any]:
        review = self._flag(REVIEW_FLAG, workspace_id)
        if review["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.review_disabled", "Review execution is disabled")
        self.require_module()
        return review

    def require_synthesis(self, workspace_id: str) -> dict[str, Any]:
        synthesis = self._flag(SYNTHESIS_FLAG, workspace_id)
        if synthesis["effective_value"] is not True:
            raise FeatureGateError(403, "feature_flag.synthesis_disabled", "Strong-model Synthesis is disabled")
        self.require_module()
        return synthesis

    def review_snapshot(self, workspace_id: str) -> dict[str, dict[str, Any]]:
        return {
            MASTER_KEY: self._setting(),
            REVIEW_FLAG: self._flag(REVIEW_FLAG, workspace_id),
            SYNTHESIS_FLAG: self._flag(SYNTHESIS_FLAG, workspace_id),
        }

    def claimable_workspace_ids(self) -> list[Any]:
        if self._setting()["effective_value"] is not True:
            return []
        global_review = self._flag(REVIEW_FLAG)
        try:
            with self.engine.connect() as connection:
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
        except SQLAlchemyError as exc:
            raise FeatureGateError(503, "feature_gates.unavailable", "Feature Gates are unavailable") from exc

import pytest
from sqlalchemy import create_engine, text

from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.settings.errors import SettingsError
from app.modules.settings.service import SettingsService
from test_review_queue import _create_job, _setup


@pytest.fixture(autouse=True)
def clean_queue_state(migrated_database):
    engine = create_engine(migrated_database)

    def clean():
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM agent_runner.review_task_attempts"))
            connection.execute(text("UPDATE integrations.worker_instances SET current_task_id = NULL"))
            connection.execute(text("DELETE FROM agent_runner.review_tasks"))
            connection.execute(text("DELETE FROM agent_runner.review_jobs"))
            connection.execute(text("DELETE FROM agent_runner.review_plan_items"))
            connection.execute(text("DELETE FROM agent_runner.review_plans"))
            connection.execute(text("DELETE FROM integrations.worker_instances"))

    clean()
    yield
    clean()
    engine.dispose()


def _set_master(engine, enabled):
    settings = SettingsService(engine)
    state = settings.resolve_setting("platform.feature.agent_runner.enabled", None, "owner")
    return settings.update_setting(
        "global", None, "platform.feature.agent_runner.enabled", enabled,
        state["etag"], "owner",
    )


def _set_flag(engine, code, enabled, workspace_id=None):
    settings = SettingsService(engine)
    state = settings.resolve_flag(code, workspace_id, "owner")
    return settings.set_flag(
        "workspace" if workspace_id else "global", workspace_id, code, enabled,
        "feature gate test", state["etag"], "owner",
    )


def _enable_review(engine):
    _set_master(engine, True)
    _set_flag(engine, "agent_runner.review.enabled", True)


def test_review_job_is_denied_by_default(migrated_database) -> None:
    engine = create_engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)
    with pytest.raises(ReviewQueueError) as caught:
        _create_job(queue, ids)
    assert caught.value.code == "feature_flag.review_disabled"
    with engine.connect() as connection:
        assert connection.execute(text(
            "SELECT count(*) FROM agent_runner.review_jobs WHERE workspace_id = :id"
        ), {"id": ids["workspace"]}).scalar_one() == 0
    engine.dispose()


def test_enabled_review_job_snapshots_effective_gates(migrated_database) -> None:
    engine = create_engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)
    _enable_review(engine)
    job = _create_job(queue, ids)
    gates = job["config_snapshot"]["execution_gates"]
    assert gates["platform.feature.agent_runner.enabled"]["effective_value"] is True
    assert gates["agent_runner.review.enabled"]["effective_value"] is True
    assert gates["agent_runner.synthesis.enabled"]["effective_value"] is False
    engine.dispose()


def test_workspace_false_override_denies_creation_and_claim(migrated_database) -> None:
    engine = create_engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)
    _enable_review(engine)
    _set_flag(engine, "agent_runner.review.enabled", False, ids["workspace"])
    with pytest.raises(ReviewQueueError) as caught:
        _create_job(queue, ids)
    assert caught.value.code == "feature_flag.review_disabled"

    _set_flag(engine, "agent_runner.review.enabled", True, ids["workspace"])
    job = _create_job(queue, ids)
    _set_flag(engine, "agent_runner.review.enabled", False, ids["workspace"])
    worker = queue.register_worker("gated-pod", ids["worker_profile"], "image-1")
    assert queue.claim(worker["id"]) is None
    assert queue.get_job(job["id"])["status"] == "queued"
    engine.dispose()


def test_claim_skips_disabled_workspace_and_keeps_enabled_workspace(migrated_database) -> None:
    engine = create_engine(migrated_database)
    queue = ReviewQueueService(engine)
    enabled = _setup(engine, queue)
    disabled = _setup(engine, queue)
    _enable_review(engine)
    enabled_job = _create_job(queue, enabled)
    _create_job(queue, disabled)
    _set_flag(engine, "agent_runner.review.enabled", False, disabled["workspace"])
    worker = queue.register_worker("gate-pod", enabled["worker_profile"], "image-1")
    task = queue.claim(worker["id"])
    assert task is not None and task["job_id"] == enabled_job["id"]
    engine.dispose()


def test_settings_outage_fails_closed(migrated_database, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(migrated_database)
    queue = ReviewQueueService(engine)
    ids = _setup(engine, queue)

    def unavailable(*args, **kwargs):
        raise SettingsError(503, "settings.unavailable", "storage unavailable")

    monkeypatch.setattr(SettingsService, "resolve_flag", unavailable)
    monkeypatch.setattr(SettingsService, "resolve_setting", unavailable)
    with pytest.raises(ReviewQueueError) as caught:
        _create_job(queue, ids)
    assert caught.value.status == 503
    assert caught.value.code == "feature_gates.unavailable"
    engine.dispose()

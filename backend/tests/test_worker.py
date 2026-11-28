import app.modules.agent_runner.worker as worker


class _Thread:
    def __init__(self, alive: bool):
        self._alive = alive

    def is_alive(self) -> bool:
        return self._alive


def test_worker_status_reports_idle_busy_and_stopped(monkeypatch) -> None:
    monkeypatch.setattr(worker, "WORKER_THREADS", 3)
    monkeypatch.setattr(
        worker,
        "_worker_threads",
        {1: _Thread(True), 2: _Thread(True), 3: _Thread(False)},
    )
    monkeypatch.setattr(
        worker,
        "_worker_states",
        {
            1: {"name": "review-worker-1", "status": "idle", "job_id": None},
            2: {"name": "review-worker-2", "status": "busy", "job_id": "job-2"},
            3: {"name": "review-worker-3", "status": "idle", "job_id": None},
        },
    )

    status = worker.get_worker_status()

    assert status["configured"] == 3
    assert status["alive"] == 2
    assert status["idle"] == 1
    assert status["busy"] == 1
    assert status["workers"][2]["status"] == "stopped"

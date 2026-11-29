from pathlib import Path
import threading
from uuid import uuid4

from app.modules.agent_runner.publisher_runner import PublisherRunner
from app.modules.agent_runner.reviewer_runner import ReviewerRunner


class FakeQueue:
    def __init__(self, task=None):
        self.task = task
        self.registered = None
        self.claimed = 0
        self.heartbeats = []
        self.failures = []
        self.stopped = []
        self.workers_reaped = 0
        self.tasks_reaped = 0

    def reap(self):
        self.tasks_reaped += 1
        return 0

    def reap_workers(self, stale_after_seconds=120):
        self.workers_reaped += 1
        return 0

    def stop_worker(self, worker_id):
        self.stopped.append(worker_id)
        return {"id": worker_id, "status": "offline"}

    def fail(self, task_id, worker_id, error_class, error):
        self.failures.append((task_id, worker_id, error_class, error))
        return {"status": "failed"}

    def get_task(self, task_id):
        return {"id": task_id, "status": "running"}

    def register_worker(self, pod_name, worker_profile_id, image_version, request_id=None):
        self.registered = (pod_name, worker_profile_id, image_version)
        return {"id": str(uuid4()), "status": "online"}

    def claim(self, worker_id):
        self.claimed += 1
        return self.task

    def heartbeat(self, worker_id, task_id):
        self.heartbeats.append((worker_id, task_id))
        return {}


def test_reviewer_registers_and_heartbeats_without_claiming_when_disabled(tmp_path: Path) -> None:
    queue = FakeQueue()
    stop = threading.Event()
    runner = ReviewerRunner(
        queue,
        executor=lambda *args: None,
        preparer=lambda *args: None,
        pod_name="reviewer-0",
        image_version="test",
        work_root=tmp_path,
        execution_enabled=False,
        stop_event=stop,
        wait=lambda seconds: stop.set(),
    )

    worker = runner.run()

    assert queue.registered == ("reviewer-0", None, "test")
    assert queue.claimed == 0
    assert queue.heartbeats == [(worker["id"], None)]
    assert queue.stopped == [worker["id"]]
    assert queue.workers_reaped == 1
    assert queue.tasks_reaped == 1


def test_reviewer_claims_one_task_and_cleans_workspace(tmp_path: Path) -> None:
    task = {"id": str(uuid4()), "job_id": str(uuid4())}
    queue = FakeQueue(task)
    stop = threading.Event()
    executions = []

    def preparer(current_task, destination):
        assert current_task == task
        destination.mkdir(parents=True)
        (destination / "README.md").write_text("fixture\n")

    def executor(current_task, worker_id, repository):
        executions.append((current_task, worker_id, repository))
        assert (repository / "README.md").is_file()

    runner = ReviewerRunner(
        queue,
        executor=executor,
        preparer=preparer,
        pod_name="reviewer-1",
        image_version="test",
        work_root=tmp_path,
        stop_event=stop,
        wait=lambda seconds: stop.set(),
    )

    worker = runner.run()

    assert queue.claimed == 1
    assert queue.tasks_reaped == 2
    assert len(executions) == 1
    assert executions[0][0] == task
    assert executions[0][1] == worker["id"]
    assert list(tmp_path.iterdir()) == []


def test_reviewer_stops_without_claiming_when_signaled(tmp_path: Path) -> None:
    queue = FakeQueue({"id": str(uuid4())})
    stop = threading.Event()
    stop.set()
    runner = ReviewerRunner(
        queue,
        executor=lambda *args: None,
        preparer=lambda *args: None,
        pod_name="reviewer-2",
        image_version="test",
        work_root=tmp_path,
        stop_event=stop,
    )

    runner.run()

    assert queue.claimed == 0


def test_reviewer_classifies_preparation_and_execution_failures(tmp_path: Path) -> None:
    preparation_task = {"id": str(uuid4()), "job_id": str(uuid4())}
    queue = FakeQueue(preparation_task)
    stop = threading.Event()

    def broken_preparer(current_task, destination):
        raise RuntimeError("clone failed")

    ReviewerRunner(
        queue,
        executor=lambda *args: None,
        preparer=broken_preparer,
        pod_name="reviewer-3",
        image_version="test",
        work_root=tmp_path,
        stop_event=stop,
        wait=lambda seconds: stop.set(),
    ).run()
    assert queue.failures[0][2:] == ("transient", "execution.repository_prepare_failed")
    assert list(tmp_path.iterdir()) == []

    execution_task = {"id": str(uuid4()), "job_id": str(uuid4())}
    queue = FakeQueue(execution_task)
    stop = threading.Event()

    def broken_executor(current_task, worker_id, repository):
        raise RuntimeError("provider process failed")

    ReviewerRunner(
        queue,
        executor=broken_executor,
        preparer=lambda task, destination: destination.mkdir(parents=True),
        pod_name="reviewer-4",
        image_version="test",
        work_root=tmp_path,
        stop_event=stop,
        wait=lambda seconds: stop.set(),
    ).run()
    assert queue.failures[0][2:] == ("transient", "execution.worker_failed")
    assert list(tmp_path.iterdir()) == []


def test_publisher_recovers_stale_attempts_and_stops(tmp_path: Path) -> None:
    stop = threading.Event()
    calls = []

    class FakePublicationService:
        def recover_stale(self, actor, older_than_seconds=900):
            calls.append((actor, older_than_seconds))
            return {"recovered": 0}

    runner = PublisherRunner(
        FakePublicationService(),
        stop_event=stop,
        wait=lambda seconds: stop.set(),
    )

    runner.run()

    assert calls == [(None, 900)]

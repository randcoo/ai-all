import logging
import os
from pathlib import Path
import signal
import tempfile
import threading
from typing import Any, Callable

from sqlalchemy import create_engine

from app.core.config import QODER_COMMAND, QODER_MAX_TURNS, WORK_ROOT
from app.modules.agent_runner.provider_execution import CodexAdapter, ProviderExecutionService, QoderAdapter
from app.modules.agent_runner.review_queue import ReviewQueueService
from app.modules.agent_runner.review_repository import prepare_task_repository
from app.modules.provider_credentials.kek import KekUnavailableError, LocalKekProvider
from app.modules.provider_credentials.service import CredentialService, UnavailableCredentialValidator


logger = logging.getLogger(__name__)


class ReviewerRunner:
    def __init__(
        self,
        queue: ReviewQueueService,
        executor: Callable[[dict[str, Any], str, Path], Any],
        preparer: Callable[[dict[str, Any], Path], Path],
        *,
        pod_name: str,
        image_version: str,
        work_root: Path,
        worker_profile_id: str | None = None,
        execution_enabled: bool = True,
        poll_interval: float = 5,
        stop_event: threading.Event | None = None,
        wait: Callable[[float], None] | None = None,
    ) -> None:
        self.queue = queue
        self.executor = executor
        self.preparer = preparer
        self.pod_name = pod_name
        self.image_version = image_version
        self.work_root = work_root
        self.worker_profile_id = worker_profile_id
        self.execution_enabled = execution_enabled
        self.poll_interval = poll_interval
        self.stop_event = stop_event or threading.Event()
        self.wait = wait or self.stop_event.wait

    def _heartbeat(self, worker_id: str, task_id: str, stop: threading.Event) -> None:
        while not stop.wait(15):
            try:
                self.queue.heartbeat(worker_id, task_id)
            except Exception:
                logger.exception("Reviewer heartbeat failed")

    def run(self) -> dict[str, Any]:
        self.queue.reap()
        worker = self.queue.register_worker(self.pod_name, self.worker_profile_id, self.image_version)
        worker_id = worker["id"]
        self.work_root.mkdir(parents=True, exist_ok=True)
        try:
            while not self.stop_event.is_set():
                if not self.execution_enabled:
                    self.queue.reap_workers()
                    self.queue.heartbeat(worker_id, None)
                    self.wait(self.poll_interval)
                    continue
                self.queue.reap()
                task = self.queue.claim(worker_id)
                if not task:
                    self.queue.reap_workers()
                    self.queue.heartbeat(worker_id, None)
                    self.wait(self.poll_interval)
                    continue
                heartbeat_stop = threading.Event()
                heartbeat = threading.Thread(target=self._heartbeat, args=(worker_id, task["id"], heartbeat_stop), daemon=True)
                heartbeat.start()
                try:
                    with tempfile.TemporaryDirectory(prefix="review-", dir=self.work_root) as temporary:
                        repository = Path(temporary) / "repo"
                        try:
                            self.preparer(task, repository)
                        except Exception:
                            logger.exception("Reviewer repository preparation failed")
                            self.queue.fail(task["id"], worker_id, "transient", "execution.repository_prepare_failed")
                            self.wait(self.poll_interval)
                            continue
                        self.executor(task, worker_id, repository)
                except Exception:
                    logger.exception("Reviewer Task execution failed")
                    try:
                        if self.queue.get_task(task["id"])["status"] == "running":
                            self.queue.fail(task["id"], worker_id, "transient", "execution.worker_failed")
                    except Exception:
                        logger.exception("Reviewer could not classify Task failure")
                finally:
                    heartbeat_stop.set()
                    heartbeat.join(timeout=1)
                self.wait(self.poll_interval)
        finally:
            self.queue.stop_worker(worker_id)
        return worker


def main() -> None:
    database_url = os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    execution_enabled = os.environ.get("REVIEWER_EXECUTION_ENABLED", "1") == "1"
    engine = create_engine(database_url)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    try:
        queue = ReviewQueueService(engine)
        if execution_enabled:
            try:
                kek = LocalKekProvider.from_env()
            except KekUnavailableError as exc:
                raise RuntimeError("NEXA_KEK_HEX is required for Reviewer execution") from exc
            credentials = CredentialService(engine, kek, UnavailableCredentialValidator())
            profile = os.environ.get("CODEX_PERMISSION_PROFILE_PATH", "").strip()
            executor = ProviderExecutionService(
                queue,
                credentials,
                {
                    "qoder": QoderAdapter(command=QODER_COMMAND, max_turns=QODER_MAX_TURNS),
                    "codex": CodexAdapter(
                        command=os.environ.get("CODEX_COMMAND", "codex"),
                        permission_profile_path=Path(profile) if profile else None,
                    ),
                },
                WORK_ROOT,
            )
            execute = lambda task, worker_id, repository: executor.execute(task["id"], worker_id, repository, stop_event=stop)
        else:
            execute = lambda *_: None
        runner = ReviewerRunner(
            queue,
            executor=execute,
            preparer=lambda task, destination: prepare_task_repository(engine, queue, task, destination, stop_event=stop),
            pod_name=os.environ.get("POD_NAME", os.environ.get("HOSTNAME", "reviewer")),
            image_version=os.environ.get("IMAGE_VERSION", "dev"),
            work_root=WORK_ROOT,
            worker_profile_id=os.environ.get("WORKER_PROFILE_ID") or None,
            execution_enabled=execution_enabled,
            stop_event=stop,
        )
        runner.run()
    finally:
        engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()

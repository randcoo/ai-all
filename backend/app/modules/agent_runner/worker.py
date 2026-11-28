import logging
import threading

from app.core.config import WORKER_THREADS
from app.modules.agent_runner.db import claim_next_job
from app.modules.agent_runner.tasks import run_review


def worker_loop(worker_id: int, stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        try:
            job = claim_next_job()
            if job is None:
                stop_event.wait(0.5)
                continue
            logging.info("worker %d started job %s", worker_id, job["id"])
            run_review(job["id"], job["request"])
            logging.info("worker %d finished job %s", worker_id, job["id"])
        except Exception:
            logging.exception("worker %d failed", worker_id)
            stop_event.wait(1)


def start_workers() -> tuple[threading.Event, list[threading.Thread]]:
    stop_event = threading.Event()
    threads = []
    for worker_id in range(1, WORKER_THREADS + 1):
        thread = threading.Thread(
            target=worker_loop,
            args=(worker_id, stop_event),
            name=f"review-worker-{worker_id}",
            daemon=True,
        )
        thread.start()
        threads.append(thread)
    return stop_event, threads


def stop_workers(
    stop_event: threading.Event,
    threads: list[threading.Thread],
) -> None:
    stop_event.set()
    for thread in threads:
        thread.join(timeout=5)

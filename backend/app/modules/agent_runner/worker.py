import logging
import threading

from app.core.config import WORKER_THREADS
from app.modules.agent_runner.db import claim_next_job
from app.modules.agent_runner.tasks import run_review

_worker_lock = threading.Lock()
_worker_threads: dict[int, threading.Thread] = {}
_worker_states: dict[int, dict] = {}


def _set_worker_state(worker_id: int, status: str, job_id: str | None = None) -> None:
    with _worker_lock:
        _worker_states[worker_id] = {
            "name": f"review-worker-{worker_id}",
            "status": status,
            "job_id": job_id,
        }


def worker_loop(worker_id: int, stop_event: threading.Event) -> None:
    _set_worker_state(worker_id, "idle")
    while not stop_event.is_set():
        job = None
        try:
            job = claim_next_job()
            if job is None:
                stop_event.wait(0.5)
                continue
            _set_worker_state(worker_id, "busy", job["id"])
            logging.info("worker %d started job %s", worker_id, job["id"])
            run_review(job["id"], job["request"])
            logging.info("worker %d finished job %s", worker_id, job["id"])
        except Exception:
            logging.exception("worker %d failed", worker_id)
            stop_event.wait(1)
        finally:
            if job is not None:
                _set_worker_state(worker_id, "idle")


def start_workers() -> tuple[threading.Event, list[threading.Thread]]:
    stop_event = threading.Event()
    threads = []
    with _worker_lock:
        _worker_threads.clear()
        _worker_states.clear()
    for worker_id in range(1, WORKER_THREADS + 1):
        _set_worker_state(worker_id, "starting")
        thread = threading.Thread(
            target=worker_loop,
            args=(worker_id, stop_event),
            name=f"review-worker-{worker_id}",
            daemon=True,
        )
        thread.start()
        with _worker_lock:
            _worker_threads[worker_id] = thread
        threads.append(thread)
    return stop_event, threads


def get_worker_status() -> dict:
    with _worker_lock:
        workers = []
        for worker_id in range(1, WORKER_THREADS + 1):
            thread = _worker_threads.get(worker_id)
            state = _worker_states.get(
                worker_id,
                {
                    "name": f"review-worker-{worker_id}",
                    "status": "stopped",
                    "job_id": None,
                },
            ).copy()
            if thread is None or not thread.is_alive():
                state["status"] = "stopped"
                state["job_id"] = None
            workers.append(state)
    return {
        "configured": WORKER_THREADS,
        "alive": sum(worker["status"] != "stopped" for worker in workers),
        "idle": sum(worker["status"] == "idle" for worker in workers),
        "busy": sum(worker["status"] == "busy" for worker in workers),
        "workers": workers,
    }


def stop_workers(
    stop_event: threading.Event,
    threads: list[threading.Thread],
) -> None:
    stop_event.set()
    for thread in threads:
        thread.join(timeout=5)

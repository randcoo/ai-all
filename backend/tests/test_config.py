import os
import subprocess
import sys


def test_worker_threads_are_capped_at_two() -> None:
    env = os.environ.copy()
    env["WORKER_THREADS"] = "5"

    output = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "from app.core.config import WORKER_THREADS; print(WORKER_THREADS)",
        ],
        env=env,
        text=True,
    )

    assert output.strip() == "2"

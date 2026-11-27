import os
from pathlib import Path

SQLITE_PATH = os.getenv("SQLITE_PATH", "./reviews.db")
API_KEY = os.getenv("API_KEY", "")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
WORK_ROOT = Path(os.getenv("WORK_ROOT", "/tmp/pr-review-service"))
COMMAND_TIMEOUT_SECONDS = int(os.getenv("COMMAND_TIMEOUT_SECONDS", "900"))
WORKER_THREADS = max(1, min(2, int(os.getenv("WORKER_THREADS", "2"))))
WORKER_ENABLED = os.getenv("WORKER_ENABLED", "1") == "1"

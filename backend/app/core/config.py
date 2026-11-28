import os
from pathlib import Path

APP_NAME = os.getenv("APP_NAME", "Nexa")
SQLITE_PATH = os.getenv("SQLITE_PATH", "./data/nexa.db")
API_KEY = os.getenv("API_KEY", "")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
WORK_ROOT = Path(os.getenv("WORK_ROOT", "/tmp/nexa"))
COMMAND_TIMEOUT_SECONDS = int(os.getenv("COMMAND_TIMEOUT_SECONDS", "900"))
WORKER_THREADS = max(1, min(2, int(os.getenv("WORKER_THREADS", "2"))))
WORKER_ENABLED = os.getenv("WORKER_ENABLED", "1") == "1"
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

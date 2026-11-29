import os
from pathlib import Path

APP_NAME = os.getenv("APP_NAME", "Nexa")
SQLITE_PATH = os.getenv("SQLITE_PATH", "./data/nexa.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
MIGRATOR_DATABASE_URL = os.getenv("MIGRATOR_DATABASE_URL", "")
AUDIT_RETENTION_DATABASE_URL = os.getenv("AUDIT_RETENTION_DATABASE_URL", "")
BOOTSTRAP_USER_ID = os.getenv("BOOTSTRAP_USER_ID", "")
API_KEY = os.getenv("API_KEY", "")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_WEBHOOK_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
WORK_ROOT = Path(os.getenv("WORK_ROOT", "/tmp/nexa"))
COMMAND_TIMEOUT_SECONDS = int(os.getenv("COMMAND_TIMEOUT_SECONDS", "900"))
QODER_COMMAND = os.getenv("QODER_COMMAND", "qoder")
QODER_CONFIG_DIR = os.getenv("QODER_CONFIG_DIR", "/data/qoder")
QODER_MODEL = os.getenv("QODER_MODEL", "").strip()
QODER_MAX_TURNS = max(1, int(os.getenv("QODER_MAX_TURNS", "20")))
GITHUB_POLL_ENABLED = os.getenv("GITHUB_POLL_ENABLED", "0") == "1"
GITHUB_POLL_REPOSITORIES = tuple(
    repository.strip()
    for repository in os.getenv("GITHUB_POLL_REPOSITORIES", "").split(",")
    if repository.strip()
)
GITHUB_POLL_INTERVAL_SECONDS = max(
    30,
    int(os.getenv("GITHUB_POLL_INTERVAL_SECONDS", "300")),
)
GITHUB_POLL_BACKOFF_SECONDS = max(
    60,
    int(os.getenv("GITHUB_POLL_BACKOFF_SECONDS", "900")),
)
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

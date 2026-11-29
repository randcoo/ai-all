import base64
import os
from pathlib import Path
import signal
import subprocess
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.github_publication_adapter import UrllibGitHubClient
from app.modules.agent_runner.review_queue import ReviewQueueError, ReviewQueueService
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.secrets import EnvironmentSecretResolver
from app.modules.github_app.service import GitHubAppService


def _run(argv: list[str], *, env: dict[str, str], cwd: Path | None = None) -> str:
    try:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation failed") from exc
    try:
        stdout, _ = process.communicate(timeout=120)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation timed out") from exc
    if process.returncode != 0:
        raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation failed")
    return stdout.strip()


def _repository_access(engine: Engine, job: dict[str, Any]) -> tuple[str, str]:
    try:
        with engine.connect() as connection:
            row = connection.execute(select(
                domain.repositories.c.owner,
                domain.repositories.c.name,
                domain.github_enterprise_instances.c.host,
            ).join(
                domain.github_enterprise_instances,
                domain.repositories.c.enterprise_instance_id == domain.github_enterprise_instances.c.id,
            ).where(domain.repositories.c.id == job["repository_id"])).mappings().first()
    except SQLAlchemyError as exc:
        raise ReviewQueueError(503, "review_queue.storage_unavailable", "Repository metadata is unavailable") from exc
    if row is None:
        raise ReviewQueueError(404, "execution.repository_not_found", "Review Job Repository not found")
    host = row["host"]
    token = os.environ.get("GITHUB_TOKEN", "") if host == "github.com" else ""
    if not token:
        try:
            with engine.connect() as connection:
                installation_id = connection.execute(select(
                    domain.workspace_github_installations.c.installation_id,
                ).where(
                    domain.workspace_github_installations.c.workspace_id == job["workspace_id"],
                    domain.workspace_github_installations.c.is_primary.is_(True),
                    domain.workspace_github_installations.c.status == "active",
                )).scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, "review_queue.storage_unavailable", "GitHub Installation binding is unavailable") from exc
        if not installation_id:
            raise ReviewQueueError(409, "execution.github_access_missing", "No active GitHub Installation or public token is configured")
        resolver = EnvironmentSecretResolver()
        service = GitHubAppService(engine, GitHubAppClient(engine, resolver, UrllibGitHubClient()), resolver)
        token_data = service.issue_token(str(installation_id))
        token = token_data["token"]
    return host, token


def prepare_task_repository(
    engine: Engine,
    queue: ReviewQueueService,
    task: dict[str, Any],
    destination: Path,
) -> Path:
    job = queue.get_job(task["job_id"])
    host, token = _repository_access(engine, job)
    repository_url = f"https://{host}/{job['request_snapshot']['repository']}.git"
    destination.parent.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(destination.parent),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_COUNT": "6",
        "GIT_CONFIG_KEY_0": "http.extraHeader",
        "GIT_CONFIG_VALUE_0": "Authorization: Basic " + base64.b64encode(f"x-access-token:{token}".encode()).decode(),
        "GIT_CONFIG_KEY_1": "http.followRedirects",
        "GIT_CONFIG_VALUE_1": "false",
        "GIT_CONFIG_KEY_2": "core.hooksPath",
        "GIT_CONFIG_VALUE_2": os.devnull,
        "GIT_CONFIG_KEY_3": "credential.helper",
        "GIT_CONFIG_VALUE_3": "",
        "GIT_CONFIG_KEY_4": "protocol.file.allow",
        "GIT_CONFIG_VALUE_4": "never",
        "GIT_CONFIG_KEY_5": "protocol.ext.allow",
        "GIT_CONFIG_VALUE_5": "never",
    }
    _run(["git", "clone", "--quiet", "--no-checkout", "--", repository_url, str(destination)], env=env)
    pull_ref = f"refs/remotes/origin/pr/{job['pr_number']}"
    _run(["git", "fetch", "--quiet", "origin", f"+refs/pull/{job['pr_number']}/head:{pull_ref}"], env=env, cwd=destination)
    _run(["git", "checkout", "--quiet", "--detach", pull_ref, "--"], env=env, cwd=destination)
    head = _run(["git", "rev-parse", "HEAD"], env=env, cwd=destination)
    if head.lower() != job["head_sha"].lower():
        raise ReviewQueueError(409, "execution.repository_head_mismatch", "Pull request Head does not match the Review Job")
    return destination

import base64
import os
from pathlib import Path
import signal
import subprocess
import time
from threading import Event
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


def _cancel_process(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()


def _run(argv: list[str], *, env: dict[str, str], cwd: Path | None = None, stop_event: Event | None = None) -> str:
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
    if stop_event is None:
        try:
            stdout, _ = process.communicate(timeout=120)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation timed out") from exc
    else:
        deadline = time.monotonic() + 120
        while True:
            if stop_event.is_set():
                _cancel_process(process)
                raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation timed out")
            try:
                stdout, _ = process.communicate(timeout=min(1, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    if process.returncode != 0:
        raise ReviewQueueError(502, "execution.repository_prepare_failed", "Repository preparation failed")
    return stdout.strip()


def _repository_access(engine: Engine, job: dict[str, Any]) -> tuple[str, str]:
    try:
        with engine.connect() as connection:
            row = connection.execute(select(
                domain.repositories.c.owner,
                domain.repositories.c.name,
                domain.repositories.c.access_mode,
                domain.repositories.c.installation_id,
                domain.repositories.c.enterprise_instance_id,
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
    if token:
        return host, token
    allowed_hosts = {
        value.strip().lower()
        for value in os.environ.get("NEXA_GITHUB_GIT_ALLOWED_HOSTS", "").split(",")
        if value.strip()
    }
    if host != "github.com" and host.lower() not in allowed_hosts:
        raise ReviewQueueError(409, "execution.github_host_not_allowed", "GHES Git host is not explicitly allowed")
    if row["access_mode"] != "github_app" or row["installation_id"] is None:
        raise ReviewQueueError(409, "execution.github_access_missing", "Repository has no bound GitHub App Installation")
    try:
        with engine.connect() as connection:
            binding = connection.execute(select(
                domain.workspace_github_installations.c.installation_id,
                domain.github_enterprise_instances.c.host,
            ).select_from(domain.workspace_github_installations)
                .join(domain.github_installations, domain.github_installations.c.id == domain.workspace_github_installations.c.installation_id)
                .join(domain.github_enterprise_instances, domain.github_enterprise_instances.c.id == domain.github_installations.c.enterprise_instance_id)
                .where(
                    domain.workspace_github_installations.c.workspace_id == job["workspace_id"],
                    domain.workspace_github_installations.c.is_primary.is_(True),
                    domain.workspace_github_installations.c.status == "active",
                    domain.github_installations.c.status == "active",
                    domain.github_installations.c.enterprise_instance_id == row["enterprise_instance_id"],
                    domain.workspace_github_installations.c.installation_id == row["installation_id"],
                )).mappings().first()
    except SQLAlchemyError as exc:
        raise ReviewQueueError(503, "review_queue.storage_unavailable", "GitHub Installation binding is unavailable") from exc
    if binding is None:
        raise ReviewQueueError(409, "execution.github_binding_mismatch", "Repository Installation does not match the Workspace primary binding")
    resolver = EnvironmentSecretResolver()
    service = GitHubAppService(engine, GitHubAppClient(engine, resolver, UrllibGitHubClient()), resolver)
    token_data = service.issue_token(str(binding["installation_id"]))
    return binding["host"], token_data["token"]


def prepare_task_repository(
    engine: Engine,
    queue: ReviewQueueService,
    task: dict[str, Any],
    destination: Path,
    stop_event: Event | None = None,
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
    _run(["git", "clone", "--quiet", "--no-checkout", "--", repository_url, str(destination)], env=env, stop_event=stop_event)
    pull_ref = f"refs/remotes/origin/pr/{job['pr_number']}"
    _run(["git", "fetch", "--quiet", "origin", f"+refs/pull/{job['pr_number']}/head:{pull_ref}"], env=env, cwd=destination, stop_event=stop_event)
    _run(["git", "checkout", "--quiet", "--detach", pull_ref, "--"], env=env, cwd=destination, stop_event=stop_event)
    head = _run(["git", "rev-parse", "HEAD"], env=env, cwd=destination, stop_event=stop_event)
    if head.lower() != job["head_sha"].lower():
        raise ReviewQueueError(409, "execution.repository_head_mismatch", "Pull request Head does not match the Review Job")
    return destination

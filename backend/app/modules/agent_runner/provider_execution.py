from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Protocol
from uuid import uuid4

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import COMMAND_TIMEOUT_SECONDS
from app.db import schema as domain
from app.modules.agent_runner.feature_gates import FeatureGateError, FeatureGateService
from app.modules.agent_runner.prompt_templates import PromptTemplateError, render_prompt
from app.modules.provider_credentials.errors import CredentialError
from app.modules.provider_credentials.isolation import temporary_provider_home
from app.modules.agent_runner.review_queue import ReviewQueueError
from app.modules.agent_runner.skill_execution import materialize_skill_snapshot
from app.modules.agent_runner.reviews import parse_structured_review


class ProviderExecutionError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            'type': f'urn:nexa:problem:{self.code}',
            'title': 'Provider Execution error',
            'status': self.status,
            'code': self.code,
            'detail': self.detail,
        }


@dataclass(frozen=True)
class ProviderRequest:
    provider_code: str
    prompt: str
    repository_path: Path
    provider_home: Path
    env: dict[str, str]
    model_id: str
    parameters: dict[str, Any]
    output_schema_path: Path
    stop_event: threading.Event | None = None


Runner = Callable[..., tuple[str, str]]


class ProviderAdapter(Protocol):
    def run(self, request: ProviderRequest) -> str:
        ...


def subprocess_runner(args: list[str], *, cwd: Path, input_text: str, env: dict[str, str], timeout: int, stop_event: threading.Event | None = None) -> tuple[str, str]:
    process = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    if stop_event is None:
        try:
            stdout, stderr = process.communicate(input=input_text, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.communicate()
            raise TimeoutError(f'Provider timed out after {timeout}s') from exc
    else:
        deadline = time.monotonic() + timeout
        pending_input = input_text
        while True:
            if stop_event.is_set():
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
                raise TimeoutError('Provider execution cancelled')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.communicate()
                raise TimeoutError(f'Provider timed out after {timeout}s')
            try:
                stdout, stderr = process.communicate(input=pending_input, timeout=min(1, remaining))
                pending_input = None
                break
            except subprocess.TimeoutExpired:
                pending_input = None
    if process.returncode != 0:
        raise RuntimeError(f'Provider exited with code {process.returncode}')
    return stdout, stderr


def _default_qoder_hook_settings() -> str:
    guard_path = Path(__file__).with_name('qoder_path_guard.py').resolve()
    command = f'{shlex.quote(sys.executable)} {shlex.quote(str(guard_path))}'
    return json.dumps({
        'hooks': {
            'PreToolUse': [{
                'matcher': 'Read|Grep|Glob',
                'hooks': [{'type': 'command', 'command': command}],
            }],
        },
    }, separators=(',', ':'))


class QoderAdapter:
    def __init__(self, runner: Runner = subprocess_runner, *, command: str = 'qoder', max_turns: int = 20, hook_settings: str | None = None) -> None:
        self.runner = runner
        self.command = command
        self.max_turns = max_turns
        self.hook_settings = hook_settings or _default_qoder_hook_settings()

    def run(self, request: ProviderRequest) -> str:
        args = [
            self.command,
            '--print',
            '--output-format', 'json',
            '--config-dir', str(request.provider_home),
            '--cwd', str(request.repository_path),
            '--permission-mode', 'dont_ask',
            '--tools', 'Read,Grep,Glob',
            '--allowed-tools', 'Read,Grep,Glob',
            '--strict-mcp-config',
            '--setting-sources', 'user',
            '--settings', self.hook_settings,
            '--max-turns', str(request.parameters.get('max_turns', self.max_turns)),
            '--no-session-persistence',
            '--model', request.model_id,
            '-',
        ]
        options = {
            "cwd": request.repository_path,
            "input_text": request.prompt,
            "env": request.env,
            "timeout": COMMAND_TIMEOUT_SECONDS,
        }
        if request.stop_event is not None:
            options["stop_event"] = request.stop_event
        try:
            stdout, _ = self.runner(args, **options)
        except (FileNotFoundError, PermissionError) as exc:
            raise ProviderExecutionError(
                503,
                "provider.command_unavailable",
                "Provider command is unavailable",
            ) from exc
        except RuntimeError as exc:
            raise ProviderExecutionError(
                502,
                "provider.execution_failed",
                "Qoder execution failed",
            ) from exc
        try:
            envelope = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ProviderExecutionError(502, 'provider.qoder_output_invalid', 'Qoder returned invalid JSON') from exc
        if not isinstance(envelope, dict) or envelope.get('is_error') or not isinstance(envelope.get('result'), str):
            raise ProviderExecutionError(502, 'provider.qoder_output_invalid', 'Qoder returned no structured result')
        return envelope['result'].strip()


class CodexAdapter:
    def __init__(self, runner: Runner = subprocess_runner, *, command: str = 'codex', permission_profile_path: Path | None = None) -> None:
        self.runner = runner
        self.command = command
        self.permission_profile_path = permission_profile_path

    def run(self, request: ProviderRequest) -> str:
        if self.permission_profile_path is None or not self.permission_profile_path.is_file():
            raise ProviderExecutionError(503, 'provider.codex_profile_unavailable', 'A trusted Codex permission profile is required')
        profile_name = 'nexa-review'
        profile_target = request.provider_home / f'{profile_name}.config.toml'
        shutil.copyfile(self.permission_profile_path, profile_target)
        profile_target.chmod(0o600)
        schema_target = request.provider_home / 'review-schema.json'
        shutil.copyfile(request.output_schema_path, schema_target)
        last_message = request.provider_home / 'last-message.txt'
        args = [
            self.command, 'exec',
            '--json',
            '--ephemeral',
            '--sandbox', 'read-only',
            '--profile', profile_name,
            '-c', 'approval_policy="never"',
            '--output-schema', str(schema_target),
            '--output-last-message', str(last_message),
            '--model', request.model_id,
            '-C', str(request.repository_path),
            '-',
        ]
        effort = request.parameters.get('reasoning_effort')
        if effort:
            args[3:3] = ['-c', f'model_reasoning_effort="{effort}"']
        options = {
            "cwd": request.repository_path,
            "input_text": request.prompt,
            "env": request.env,
            "timeout": COMMAND_TIMEOUT_SECONDS,
        }
        if request.stop_event is not None:
            options["stop_event"] = request.stop_event
        try:
            self.runner(args, **options)
        except (FileNotFoundError, PermissionError) as exc:
            raise ProviderExecutionError(
                503,
                "provider.command_unavailable",
                "Provider command is unavailable",
            ) from exc
        except RuntimeError as exc:
            raise ProviderExecutionError(
                502,
                "provider.execution_failed",
                "Codex execution failed",
            ) from exc
        if not last_message.is_file():
            raise ProviderExecutionError(502, 'provider.codex_output_missing', 'Codex did not produce a final message')
        return last_message.read_text().strip()


class ProviderExecutionService:
    def __init__(
        self,
        queue: Any,
        credentials: Any,
        adapters: dict[str, ProviderAdapter],
        work_root: Path,
        *,
        heartbeat_seconds: float = 15.0,
    ) -> None:
        if heartbeat_seconds <= 0:
            raise ValueError("heartbeat_seconds must be positive")
        self.queue = queue
        self.gates = FeatureGateService(queue.engine)
        self.credentials = credentials
        self.adapters = adapters
        self.work_root = Path(work_root).resolve()
        self.work_root.mkdir(parents=True, exist_ok=True)
        self.heartbeat_seconds = heartbeat_seconds
        self.schema_path = Path(__file__).with_name("review_schema.json").resolve()

    def _validate_repository(self, repository_path: Path) -> Path:
        try:
            repository = Path(repository_path).resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise ProviderExecutionError(
                400, "execution.repository_invalid", "Repository path is invalid"
            ) from exc
        if not repository.is_relative_to(self.work_root) or not repository.is_dir():
            raise ProviderExecutionError(
                400,
                "execution.repository_outside_work_root",
                "Repository is outside the work root",
            )
        try:
            for path in repository.rglob("*"):
                if not path.is_symlink():
                    continue
                target = path.resolve(strict=False)
                if not target.is_relative_to(repository):
                    raise ProviderExecutionError(
                        400,
                        "execution.repository_symlink_escape",
                        "Repository contains a symlink outside its root",
                    )
        except OSError as exc:
            raise ProviderExecutionError(
                400, "execution.repository_invalid", "Repository path cannot be inspected"
            ) from exc
        return repository

    def _task(self, task_id: str, worker_id: str) -> dict[str, Any]:
        task = self.queue.get_task(task_id)
        if task["status"] != "running" or task["worker_id"] is None:
            raise ProviderExecutionError(
                409, "execution.task_not_running", "Task is not running"
            )
        if str(task["worker_id"]) != str(worker_id):
            raise ProviderExecutionError(
                409, "execution.worker_mismatch", "Task belongs to another Worker"
            )
        if task["provider_credential_id"] is None or task["credential_version"] is None:
            raise ProviderExecutionError(
                400, "execution.credential_missing", "Task has no Credential snapshot"
            )
        task["model_id"] = (task.get("config_snapshot") or {}).get("model_id")
        if not task["model_id"]:
            raise ProviderExecutionError(
                400, "execution.model_missing", "Task has no Model snapshot"
            )
        with self.queue.engine.connect() as connection:
            attempt = connection.execute(
                select(domain.review_task_attempts.c.id)
                .where(
                    domain.review_task_attempts.c.task_id == task_id,
                    domain.review_task_attempts.c.status == "running",
                )
                .order_by(domain.review_task_attempts.c.attempt_number.desc())
                .limit(1)
            ).first()
        if attempt is None:
            raise ProviderExecutionError(
                409, "execution.attempt_missing", "Running Task has no Attempt"
            )
        task["attempt_id"] = str(attempt[0])
        return task

    def _prompt(self, task: dict[str, Any], job: dict[str, Any], automatic_skills: list[str] | None = None) -> str:
        snapshot = task["prompt_snapshot"]
        if snapshot:
            try:
                prompt = render_prompt(
                    snapshot["manifest"], snapshot["resolved_variables"]
                )
            except PromptTemplateError as exc:
                raise ProviderExecutionError(
                    400, "execution.prompt_invalid", exc.detail
                ) from exc
        else:
            request = job.get("request_snapshot") or {}
            diff = request.get("diff") or ""
            prompt = (
                "Review the following pull request diff. Report only actionable findings.\n\n"
                f"<nexa-review-diff>\n{diff}\n</nexa-review-diff>"
            )
        custom_prompt = (task.get("config_snapshot") or {}).get("custom_prompt")
        if custom_prompt:
            prompt += (
                "\n\nAdditional review instructions from the API caller:\n"
                f"{custom_prompt}"
            )
        if automatic_skills:
            prompt += (
                "\n\nPublished Nexa Skills installed for this Task: "
                + ", ".join(automatic_skills)
                + ". Apply them automatically while keeping the read-only tool policy."
            )
        schema = self.schema_path.read_text(encoding="utf-8")
        return f"{prompt}\n\nReturn JSON only, matching this output schema:\n{schema}"

    def _finding_rows(
        self, task: dict[str, Any], review: Any, attempt_id: str
    ) -> list[dict[str, Any]]:
        rows = []
        for finding in review.findings:
            fingerprint_payload = {
                "path": finding.path,
                "line": finding.line,
                "side": finding.side.lower(),
                "issue_type": finding.issue_type,
            }
            fingerprint = hashlib.sha256(
                json.dumps(
                    fingerprint_payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()
            fingerprint = f"sha256:{fingerprint}"
            rows.append(
                {
                    "id": str(uuid4()),
                    "task_id": task["id"],
                    "attempt_id": attempt_id,
                    "provider_code": task["provider_code"],
                    "model_id": task["model_id"],
                    "severity": finding.severity.lower(),
                    "issue_type": finding.issue_type,
                    "title": finding.title,
                    "path": finding.path,
                    "line": finding.line,
                    "side": finding.side.lower(),
                    "body": finding.body,
                    "suggestion": finding.suggestion,
                    "fingerprint": fingerprint,
                    "translations": (
                        {
                            language: value.model_dump(mode="json")
                            for language, value in finding.translations.items()
                        }
                        if finding.translations
                        else None
                    ),
                    "status": "raw",
                }
            )
        return rows

    def _audit(
        self,
        engine: Engine,
        task: dict[str, Any],
        *,
        success: bool,
        duration_ms: int,
        code: str | None = None,
    ) -> None:
        skill = task.get("skill_snapshot")
        metadata = {
            "provider_code": task["provider_code"],
            "model_id": task["model_id"],
            "attempt_id": task["attempt_id"],
            "duration_ms": duration_ms,
            "error_code": code,
        }
        if isinstance(skill, dict):
            entries = skill.get("skill_entries")
            metadata.update(
                skill_version_id=task.get("skill_version_id"),
                skill_entry_count=len(entries) if isinstance(entries, list) else 0,
            )
        with engine.begin() as connection:
            connection.execute(
                insert(domain.audit_events).values(
                    id=uuid4(),
                    workspace_id=task["workspace_id"],
                    actor_type="service",
                    auth_method="worker_execution",
                    request_id=str(task["worker_id"]),
                    action=(
                        "provider_execution.succeeded"
                        if success
                        else "provider_execution.failed"
                    ),
                    target_type="review_task",
                    target_id=task["id"],
                    metadata=metadata,
                )
            )

    def _heartbeat(
        self,
        task: dict[str, Any],
        stop: threading.Event,
        errors: list[Exception],
    ) -> threading.Thread:
        def run() -> None:
            while not stop.wait(self.heartbeat_seconds):
                try:
                    self.queue.heartbeat(task["worker_id"], task["id"])
                except Exception as exc:
                    errors.append(exc)
                    return

        thread = threading.Thread(
            target=run,
            name=f"nexa-provider-heartbeat-{task['id']}",
            daemon=True,
        )
        thread.start()
        return thread

    def execute(
        self, task_id: str, worker_id: str, repository_path: Path, *, stop_event: threading.Event | None = None
    ) -> dict[str, Any]:
        started = time.monotonic()
        task = self._task(task_id, worker_id)
        job = self.queue.get_job(task["job_id"])
        task["workspace_id"] = job["workspace_id"]
        try:
            try:
                self.gates.require_review(task["workspace_id"])
            except FeatureGateError as exc:
                raise ProviderExecutionError(exc.status, exc.code, exc.detail) from exc
            repository = self._validate_repository(repository_path)
            try:
                credential = self.credentials.resolve(
                    {
                        "credential_id": str(task["provider_credential_id"]),
                        "credential_version": task["credential_version"],
                        "credential_owner_user_id": str(task["credential_owner_user_id"]),
                        "provider_code": task["provider_code"],
                        "credential_kek_version": task["credential_kek_version"],
                    }
                )
            except CredentialError as exc:
                raise ProviderExecutionError(
                    exc.status, exc.code, "Snapshotted Credential is not usable"
                ) from exc
            if credential.provider_code != task["provider_code"]:
                raise ProviderExecutionError(
                    409,
                    "credential.provider_mismatch",
                    "Snapshotted Credential Provider does not match the Task",
                )
            provider_code = task["provider_code"]
            adapter = self.adapters.get(provider_code)
            if adapter is None:
                raise ProviderExecutionError(
                    503,
                    "execution.provider_unavailable",
                    f"Provider '{provider_code}' is not configured",
                )
            parameters = (task.get("config_snapshot") or {}).get("parameters") or {}
            stop_heartbeat = threading.Event()
            heartbeat_errors: list[Exception] = []
            thread: threading.Thread | None = None
            raw_output: str | None = None
            try:
                with temporary_provider_home(
                    credential,
                    self.work_root / "provider-homes",
                    self.schema_path,
                ) as (home, home_env):
                    thread = self._heartbeat(task, stop_heartbeat, heartbeat_errors)
                    env = {
                        "PATH": os.environ.get("PATH", ""),
                        "HOME": str(home),
                        "CI": "1",
                        "NEXA_REVIEW_ROOT": str(repository),
                    }
                    env.update(home_env)
                    automatic_skills = []
                    if task.get("skill_snapshot") is not None:
                        automatic_skills = materialize_skill_snapshot(task["skill_snapshot"], home, provider_code)
                    prompt = self._prompt(task, job, automatic_skills)
                    request = ProviderRequest(
                        provider_code=provider_code,
                        prompt=prompt,
                        repository_path=repository,
                        provider_home=home,
                        env=env,
                        model_id=task["model_id"],
                        parameters=parameters,
                        output_schema_path=home / "review_schema.json",
                        stop_event=stop_event,
                    )
                    try:
                        self.gates.require_review(task["workspace_id"])
                    except FeatureGateError as exc:
                        raise ProviderExecutionError(exc.status, exc.code, exc.detail) from exc
                    raw_output = adapter.run(request)
            finally:
                stop_heartbeat.set()
                if thread is not None:
                    thread.join(timeout=self.heartbeat_seconds + 1)
            if heartbeat_errors:
                raise ProviderExecutionError(
                    409,
                    "execution.lease_lost",
                    "Provider execution lost its Task lease",
                )
            try:
                review = parse_structured_review(raw_output or "")
            except ValueError as exc:
                raise ProviderExecutionError(
                    502,
                    "provider.output_invalid",
                    "Provider output failed schema validation",
                ) from exc
            result = self.queue.complete_with_findings(
                task_id=task_id,
                worker_id=worker_id,
                findings=self._finding_rows(task, review, task["attempt_id"]),
                result={
                    "provider_code": provider_code,
                    "model_id": task["model_id"],
                    "summary": review.summary,
                },
                raw_output=raw_output,
                summary=review.summary,
            )
            self._audit(
                self.queue.engine,
                task,
                success=True,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            return result
        except ReviewQueueError:
            raise
        except ProviderExecutionError as exc:
            self.queue.fail(
                task_id,
                worker_id,
                "permanent" if exc.status in {400, 401, 403, 409, 502, 503} and exc.code != "feature_gates.unavailable" else "transient",
                exc.code,
            )
            self._audit(
                self.queue.engine,
                task,
                success=False,
                duration_ms=round((time.monotonic() - started) * 1000),
                code=exc.code,
            )
            raise
        except TimeoutError as exc:
            code = "execution.provider_timeout"
            self.queue.fail(task_id, worker_id, "transient", code)
            self._audit(
                self.queue.engine,
                task,
                success=False,
                duration_ms=round((time.monotonic() - started) * 1000),
                code=code,
            )
            raise ProviderExecutionError(
                504, code, "Provider execution timed out"
            ) from exc
        except (OSError, RuntimeError) as exc:
            code = "execution.provider_failed"
            self.queue.fail(task_id, worker_id, "transient", code)
            self._audit(
                self.queue.engine,
                task,
                success=False,
                duration_ms=round((time.monotonic() - started) * 1000),
                code=code,
            )
            raise ProviderExecutionError(
                502, code, "Provider execution failed"
            ) from exc
        except SQLAlchemyError:
            raise
        except Exception as exc:
            code = "execution.internal_error"
            self.queue.fail(task_id, worker_id, "permanent", code)
            self._audit(
                self.queue.engine,
                task,
                success=False,
                duration_ms=round((time.monotonic() - started) * 1000),
                code=code,
            )
            raise ProviderExecutionError(
                500, code, "Provider execution failed unexpectedly"
            ) from exc

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, func, insert, or_, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.feature_gates import FeatureGateError, FeatureGateService
from app.modules.agent_runner.skill_bundles import SkillBundleError
from app.modules.agent_runner.skill_execution import capture_skill_snapshot


LEASE_SECONDS = 60

# Marker GitHub requires on every remediation Pull Request body. Kept here so the
# queue can recognize self-generated remediation PRs without trusting the caller.
REMEDIATION_PR_MARKER = "<!-- nexa:remediation -->"
REMEDIATION_BRANCH_PREFIX = "nexa/remediation/"


def is_remediation_pull_request(
    *, pr_body: str | None = None, branch_name: str | None = None
) -> bool:
    """Return True when a PR is one Nexa opened to remediate its own findings.

    Both signals are produced exclusively by the publication adapter, so honoring
    them here cannot let a human-authored PR opt into automated remediation.
    """
    if isinstance(pr_body, str) and REMEDIATION_PR_MARKER in pr_body:
        return True
    return isinstance(branch_name, str) and branch_name.startswith(REMEDIATION_BRANCH_PREFIX)


class ReviewQueueError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            'type': f'urn:nexa:problem:{self.code}',
            'title': 'Review Queue error',
            'status': self.status,
            'code': self.code,
            'detail': self.detail,
        }


def _jsonable(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


class ReviewQueueService:
    def __init__(self, engine: Engine, skill_root: Path | None = None) -> None:
        self.engine = engine
        self.skill_root = Path(skill_root or os.getenv("NEXA_SKILL_BUNDLE_ROOT", "/data/skill-bundles"))
        self.gates = FeatureGateService(engine)

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _audit(self, connection, action: str, target_type: str, target_id: str, workspace_id: str | None = None, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type='service', auth_method='api_key',
            request_id=(metadata or {}).get('request_id') or str(uuid4()), action=action,
            target_type=target_type, target_id=target_id,
            metadata={'workspace_id': workspace_id, **(metadata or {})}, security_class='standard',
        ))

    def create_plan(self, workspace_id: str, key: str, name: str, description: str, request_id: str | None = None) -> dict[str, Any]:
        if not key or not name or not description:
            raise ReviewQueueError(400, 'review_plan.invalid', 'key, name, and description are required')
        plan_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
                    raise ReviewQueueError(404, 'review_plan.workspace_not_found', 'Workspace not found')
                connection.execute(insert(domain.review_plans).values(
                    id=plan_id, workspace_id=workspace_id, key=key, name=name,
                    description=description, enabled=True, created_at=now, updated_at=now,
                ))
                self._audit(connection, 'review_plan.created', 'review_plan', str(plan_id), workspace_id, {'request_id': request_id})
        except ReviewQueueError:
            raise
        except IntegrityError as exc:
            raise ReviewQueueError(409, 'review_plan.key_conflict', 'Review Plan key already exists') from exc
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return {'id': str(plan_id), 'workspace_id': workspace_id, 'key': key, 'name': name, 'description': description, 'enabled': True}

    def add_plan_item(self, plan_id: str, workspace_id: str, role: str, required: bool, order: int, worker_profile_id: str, model_profile_id: str, prompt_version_id: str | None = None, skill_version_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        if not role or type(order) is not int or order <= 0:
            raise ReviewQueueError(400, 'review_plan.item_invalid', 'role and positive order are required')
        item_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                plan = connection.execute(select(domain.review_plans).where(
                    domain.review_plans.c.id == plan_id,
                    domain.review_plans.c.workspace_id == workspace_id,
                    domain.review_plans.c.deleted_at.is_(None),
                )).first()
                if plan is None:
                    raise ReviewQueueError(404, 'review_plan.not_found', 'Review Plan not found')
                for table, column, value, code in (
                    (domain.worker_profiles, domain.worker_profiles.c.id, worker_profile_id, 'worker_profile_not_found'),
                    (domain.model_profiles, domain.model_profiles.c.id, model_profile_id, 'model_profile_not_found'),
                ):
                    if connection.execute(select(column).where(column == value, table.c.workspace_id == workspace_id, table.c.deleted_at.is_(None))).first() is None:
                        raise ReviewQueueError(404, f'review_plan.{code}', code.replace('_', ' '))
                if prompt_version_id:
                    prompt = connection.execute(select(domain.prompt_template_versions).join(domain.prompt_templates).where(
                        domain.prompt_template_versions.c.id == prompt_version_id,
                        domain.prompt_templates.c.workspace_id == workspace_id,
                        domain.prompt_template_versions.c.status == 'published',
                    )).first()
                    if prompt is None:
                        raise ReviewQueueError(404, 'review_plan.prompt_not_published', 'Prompt version must be published')
                if skill_version_id:
                    skill = connection.execute(select(domain.skill_bundle_versions).join(domain.skill_bundles).where(
                        domain.skill_bundle_versions.c.id == skill_version_id,
                        domain.skill_bundles.c.workspace_id == workspace_id,
                        domain.skill_bundle_versions.c.status == 'published',
                    )).first()
                    if skill is None:
                        raise ReviewQueueError(404, 'review_plan.skill_not_published', 'Skill version must be published')
                connection.execute(insert(domain.review_plan_items).values(
                    id=item_id, plan_id=plan_id, role=role, required=required, order=order,
                    worker_profile_id=worker_profile_id, model_profile_id=model_profile_id,
                    prompt_version_id=prompt_version_id, skill_version_id=skill_version_id,
                    created_at=now, updated_at=now,
                ))
                self._audit(connection, 'review_plan.item_added', 'review_plan_item', str(item_id), workspace_id, {'request_id': request_id})
        except ReviewQueueError:
            raise
        except IntegrityError as exc:
            raise ReviewQueueError(409, 'review_plan.item_conflict', 'Plan Item role/model or order conflicts') from exc
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return {'id': str(item_id), 'plan_id': plan_id, 'role': role, 'required': required, 'order': order}

    def create_job(self, workspace_id: str, repository_id: str, pr_number: int, base_branch: str, head_sha: str, plan_id: str, creator_user_id: str, diff: str, mode: str = 'standard', custom_prompt: str | None = None, source: str = 'api', request_id: str | None = None, pr_title: str = '', pr_body: str = '', automation_created: bool = False) -> dict[str, Any]:
        try:
            with self.gates.execution_guard(workspace_id, require_review=True) as gate_snapshot:
                return self._create_job(
                    workspace_id, repository_id, pr_number, base_branch, head_sha, plan_id,
                    creator_user_id, diff, mode, custom_prompt, source, request_id,
                    pr_title, pr_body, gate_snapshot=gate_snapshot, automation_created=automation_created,
                )
        except FeatureGateError as exc:
            raise ReviewQueueError(exc.status, exc.code, exc.detail) from exc

    def _create_job(self, workspace_id: str, repository_id: str, pr_number: int, base_branch: str, head_sha: str, plan_id: str, creator_user_id: str, diff: str, mode: str = 'standard', custom_prompt: str | None = None, source: str = 'api', request_id: str | None = None, pr_title: str = '', pr_body: str = '', gate_snapshot: dict[str, Any] | None = None, automation_created: bool = False) -> dict[str, Any]:
        if type(pr_number) is not int or pr_number <= 0 or len(head_sha) != 40 or any(char not in '0123456789abcdef' for char in head_sha):
            raise ReviewQueueError(400, 'review_job.request_invalid', 'PR number or Head SHA is invalid')
        if not isinstance(diff, str):
            raise ReviewQueueError(400, 'review_job.request_invalid', 'diff must be a string')
        automation_created = automation_created or is_remediation_pull_request(pr_body=pr_body)
        job_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                repository = connection.execute(select(domain.repositories).where(
                    domain.repositories.c.id == repository_id,
                    domain.repositories.c.workspace_id == workspace_id,
                    domain.repositories.c.deleted_at.is_(None),
                )).mappings().first()
                if repository is None:
                    raise ReviewQueueError(404, 'review_job.repository_not_found', 'Repository not found')
                items = connection.execute(select(domain.review_plan_items).where(
                    domain.review_plan_items.c.plan_id == plan_id,
                ).order_by(domain.review_plan_items.c.required.desc(), domain.review_plan_items.c.order)).mappings().all()
                if not items:
                    raise ReviewQueueError(400, 'review_job.plan_empty', 'Review Plan has no items')
                task_rows = []
                for item in items:
                    model = connection.execute(select(domain.model_profiles).where(
                        domain.model_profiles.c.id == item['model_profile_id'],
                        domain.model_profiles.c.workspace_id == workspace_id,
                        domain.model_profiles.c.deleted_at.is_(None),
                    )).mappings().first()
                    if model is None:
                        raise ReviewQueueError(404, 'review_job.model_not_found', 'Model Profile not found')
                    credential = connection.execute(select(domain.provider_credentials).where(
                        domain.provider_credentials.c.user_id == creator_user_id,
                        domain.provider_credentials.c.provider_code == model['provider_code'],
                        domain.provider_credentials.c.status == 'active',
                    ).with_for_update()).mappings().first()
                    if credential is None:
                        raise ReviewQueueError(409, 'review_job.credential_missing', 'No active Provider Credential for Job creator')
                    prompt_snapshot = None
                    prompt_checksum = None
                    if item['prompt_version_id']:
                        prompt = connection.execute(select(domain.prompt_template_versions).where(
                            domain.prompt_template_versions.c.id == item['prompt_version_id'],
                            domain.prompt_template_versions.c.status == 'published',
                        )).mappings().first()
                        if prompt is None:
                            raise ReviewQueueError(409, 'review_job.prompt_not_published', 'Prompt version is not published')
                        prompt_snapshot = {
                            'key': prompt['manifest']['key'], 'version': prompt['version'],
                            'checksum': prompt['checksum'], 'manifest': prompt['manifest'],
                            'resolved_variables': {
                                'repository': repository['full_name'],
                                'pull_request_number': pr_number,
                                'diff': diff,
                            },
                        }
                        prompt_checksum = prompt['checksum']
                    skill_snapshot = None
                    skill_checksum = None
                    if item['skill_version_id']:
                        skill = connection.execute(select(domain.skill_bundle_versions).join(domain.skill_bundles).where(
                            domain.skill_bundle_versions.c.id == item['skill_version_id'],
                            domain.skill_bundle_versions.c.status == 'published',
                        )).mappings().first()
                        if skill is None:
                            raise ReviewQueueError(409, 'review_job.skill_not_published', 'Skill version is not published')
                        skill_snapshot = capture_skill_snapshot(dict(skill), model['provider_code'], self.skill_root)
                        skill_checksum = skill['checksum']
                    config_snapshot = {
                        'model_profile_id': str(model['id']), 'model_id': model['model_id'],
                        'parameters': model['parameters'], 'provider_code': model['provider_code'],
                        'tool_policy': 'read_only', 'custom_prompt': custom_prompt,
                    }
                    task_rows.append({
                        'id': uuid4(), 'job_id': job_id, 'plan_item_id': item['id'],
                        'role': item['role'], 'required': item['required'], 'order': item['order'],
                        'worker_profile_id': item['worker_profile_id'], 'model_profile_id': model['id'],
                        'provider_code': model['provider_code'], 'provider_credential_id': credential['id'],
                        'credential_version': credential['version'], 'credential_kek_version': credential['kek_version'],
                        'credential_status_snapshot': credential['status'], 'credential_owner_user_id': credential['user_id'],
                        'prompt_version_id': item['prompt_version_id'], 'skill_version_id': item['skill_version_id'],
                        'prompt_snapshot': prompt_snapshot, 'skill_snapshot': skill_snapshot,
                        'prompt_checksum': prompt_checksum, 'skill_checksum': skill_checksum,
                        'config_snapshot': config_snapshot, 'status': 'queued',
                        'attempt_count': 0, 'auto_retry_remaining': 3, 'queued_at': now,
                        'created_at': now, 'updated_at': now,
                    })
                connection.execute(insert(domain.review_jobs).values(
                    id=job_id, workspace_id=workspace_id, repository_id=repository_id,
                    pr_number=pr_number, base_branch=base_branch, head_sha=head_sha,
                    mode=mode, custom_prompt=custom_prompt, source=source, status='queued',
                    review_status='awaiting_review', synthesis_status='not_started', manual_synthesis=False,
                    automation_created=automation_created,
                    request_snapshot={'repository': repository['full_name'], 'pull_request': pr_number, 'title': pr_title, 'body': pr_body, 'diff': diff},
                    config_snapshot={'plan_id': plan_id, 'creator_user_id': creator_user_id, 'execution_gates': gate_snapshot},
                    queued_at=now, created_at=now, updated_at=now,
                ))
                connection.execute(insert(domain.review_tasks), task_rows)
                self._audit(connection, 'review_job.created', 'review_job', str(job_id), workspace_id, {'request_id': request_id, 'plan_id': plan_id, 'task_count': len(task_rows)})
        except ReviewQueueError:
            raise
        except SkillBundleError as exc:
            raise ReviewQueueError(exc.status, exc.code, exc.detail) from exc
        except IntegrityError as exc:
            raise ReviewQueueError(409, 'review_job.conflict', 'Review Job or Task snapshot conflicts') from exc
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_job(job_id)

    def register_worker(self, pod_name: str, worker_profile_id: str | None, image_version: str, request_id: str | None = None) -> dict[str, Any]:
        if not pod_name or not image_version:
            raise ReviewQueueError(400, 'review_worker.invalid', 'pod_name and image_version are required')
        now = self._now()
        try:
            with self.engine.begin() as connection:
                existing = connection.execute(select(domain.worker_instances).where(
                    domain.worker_instances.c.pod_name == pod_name,
                ).with_for_update()).mappings().first()
                if existing is not None:
                    if existing['current_task_id'] is not None:
                        raise ReviewQueueError(409, 'review_worker.pod_busy', 'Worker Pod still owns a Task')
                    connection.execute(update(domain.worker_instances).where(
                        domain.worker_instances.c.id == existing['id'],
                    ).values(
                        worker_profile_id=worker_profile_id, image_version=image_version,
                        status='online', last_heartbeat_at=now, started_at=now,
                        stopped_at=None, updated_at=now,
                    ))
                    worker_id = existing['id']
                else:
                    worker_id = uuid4()
                    connection.execute(insert(domain.worker_instances).values(
                        id=worker_id, pod_name=pod_name, worker_profile_id=worker_profile_id,
                        image_version=image_version, status='online', current_task_id=None,
                        last_heartbeat_at=now, started_at=now, created_at=now, updated_at=now,
                    ))
                self._audit(connection, 'review_worker.registered', 'worker_instance', str(worker_id), metadata={'request_id': request_id})
        except ReviewQueueError:
            raise
        except IntegrityError as exc:
            raise ReviewQueueError(409, 'review_worker.pod_conflict', 'Worker Pod name already exists') from exc
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return {'id': str(worker_id), 'pod_name': pod_name, 'status': 'online', 'current_task_id': None}

    def stop_worker(self, worker_id: str, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                worker = connection.execute(select(domain.worker_instances).where(
                    domain.worker_instances.c.id == worker_id,
                ).with_for_update()).mappings().first()
                if worker is None:
                    raise ReviewQueueError(404, 'review_worker.not_found', 'Worker not found')
                if worker['current_task_id'] is not None:
                    raise ReviewQueueError(409, 'review_worker.not_idle', 'Worker is not idle')
                connection.execute(update(domain.worker_instances).where(
                    domain.worker_instances.c.id == worker_id,
                ).values(status='offline', stopped_at=now, updated_at=now))
                self._audit(connection, 'review_worker.stopped', 'worker_instance', worker_id, metadata={'request_id': request_id})
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return {'id': worker_id, 'status': 'offline'}

    def reap_workers(self, stale_after_seconds: int = 120) -> int:
        if stale_after_seconds <= 0:
            raise ReviewQueueError(400, 'review_worker.stale_window_invalid', 'Stale window must be positive')
        now = self._now()
        cutoff = now - timedelta(seconds=stale_after_seconds)
        count = 0
        try:
            with self.engine.begin() as connection:
                rows = connection.execute(select(domain.worker_instances).where(
                    domain.worker_instances.c.current_task_id.is_(None),
                    domain.worker_instances.c.status != 'offline',
                    domain.worker_instances.c.last_heartbeat_at < cutoff,
                ).with_for_update(skip_locked=True)).mappings().all()
                for worker in rows:
                    connection.execute(update(domain.worker_instances).where(
                        domain.worker_instances.c.id == worker['id'],
                    ).values(status='offline', stopped_at=now, updated_at=now))
                    self._audit(connection, 'review_worker.recovered', 'worker_instance', worker['id'], metadata={'code': 'heartbeat_stale'})
                    count += 1
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return count

    def _task_metadata(self, row) -> dict[str, Any]:
        return _jsonable(dict(row))

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(select(domain.review_tasks).where(domain.review_tasks.c.id == task_id)).mappings().first()
        if row is None:
            raise ReviewQueueError(404, 'review_task.not_found', 'Review Task not found')
        return self._task_metadata(row)

    def list_tasks(self, job_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(select(domain.review_tasks).where(
                domain.review_tasks.c.job_id == job_id,
            ).order_by(domain.review_tasks.c.required.desc(), domain.review_tasks.c.order)).mappings().all()
        return [self._task_metadata(row) for row in rows]

    def _job_metadata_query(self):
        columns = (
            domain.review_jobs.c.id, domain.review_jobs.c.workspace_id,
            domain.review_jobs.c.repository_id, domain.review_jobs.c.pr_number,
            domain.review_jobs.c.base_branch, domain.review_jobs.c.head_sha,
            domain.review_jobs.c.mode, domain.review_jobs.c.source,
            domain.review_jobs.c.status, domain.review_jobs.c.review_status,
            domain.review_jobs.c.synthesis_status, domain.review_jobs.c.manual_synthesis,
            domain.review_jobs.c.summary, domain.review_jobs.c.error,
            domain.review_jobs.c.queued_at, domain.review_jobs.c.started_at,
            domain.review_jobs.c.finished_at, domain.review_jobs.c.created_at,
            domain.review_jobs.c.updated_at, domain.repositories.c.full_name.label('repository'),
        )
        counts = {
            name: select(func.count()).select_from(domain.findings).where(
                domain.findings.c.job_id == domain.review_jobs.c.id,
                domain.findings.c.status == status,
            ).correlate(domain.review_jobs).scalar_subquery().label(name)
            for name, status in {
                'finding_count': None, 'pending_count': 'pending', 'approved_count': 'approved',
                'changes_requested_count': 'changes_requested', 'published_count': 'published',
                'failed_count': 'failed',
            }.items()
        }
        return select(*columns, *counts.values()).select_from(
            domain.review_jobs,
        ).join(
            domain.repositories, domain.repositories.c.id == domain.review_jobs.c.repository_id,
        )

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self.engine.connect() as connection:
            row = connection.execute(select(domain.review_jobs).where(domain.review_jobs.c.id == job_id)).mappings().first()
        if row is None:
            raise ReviewQueueError(404, 'review_job.not_found', 'Review Job not found')
        return _jsonable(dict(row))

    def get_job_metadata(self, job_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                row = connection.execute(self._job_metadata_query().where(
                    domain.review_jobs.c.id == job_id,
                )).mappings().first()
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        if row is None:
            raise ReviewQueueError(404, 'review_job.not_found', 'Review Job not found')
        return _jsonable(dict(row))

    def list_jobs(self, workspace_id: str, limit: int = 100) -> list[dict[str, Any]]:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ReviewQueueError(400, 'review_job.limit_invalid', 'limit must be between 1 and 200')
        query = self._job_metadata_query()
        try:
            with self.engine.connect() as connection:
                if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
                    raise ReviewQueueError(404, 'review_job.workspace_not_found', 'Workspace not found')
                rows = connection.execute(query.where(
                    domain.review_jobs.c.workspace_id == workspace_id,
                ).order_by(domain.review_jobs.c.queued_at.desc(), domain.review_jobs.c.id.desc()).limit(limit)).mappings().all()
            return [_jsonable(dict(row)) for row in rows]
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc

    def list_workers(self) -> dict[str, Any]:
        columns = (
            domain.worker_instances.c.id, domain.worker_instances.c.pod_name,
            domain.worker_instances.c.status, domain.worker_instances.c.current_task_id,
            domain.worker_instances.c.image_version, domain.worker_instances.c.last_heartbeat_at,
            domain.worker_instances.c.started_at, domain.worker_instances.c.stopped_at,
        )
        try:
            with self.engine.connect() as connection:
                workers = [_jsonable(dict(row)) for row in connection.execute(
                    select(*columns).order_by(domain.worker_instances.c.started_at, domain.worker_instances.c.id)
                ).mappings()]
                alive = sum(worker['status'] in {'starting', 'online', 'busy'} for worker in workers)
                job_counts = dict(connection.execute(
                    select(domain.review_jobs.c.status, func.count()).group_by(domain.review_jobs.c.status)
                ).all())
            return {
                'alive': alive,
                'idle': sum(worker['status'] == 'online' for worker in workers),
                'busy': sum(worker['status'] == 'busy' for worker in workers),
                'queued_jobs': job_counts.get('queued', 0),
                'running_jobs': job_counts.get('running', 0) + job_counts.get('aggregating', 0),
                'workers': workers,
            }
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc

    def claim(self, worker_id: str) -> dict[str, Any] | None:
        now = self._now()
        task_id = None
        try:
            with self.engine.begin() as connection:
                self.gates.lock(connection)
                allowed_workspaces = self.gates.claimable_workspace_ids(connection=connection)
                if not allowed_workspaces:
                    return None
                worker = connection.execute(select(domain.worker_instances).where(
                    domain.worker_instances.c.id == worker_id,
                ).with_for_update()).mappings().first()
                if worker is None or worker['status'] not in {'online', 'busy'} or worker['current_task_id'] is not None:
                    return None
                task = connection.execute(select(domain.review_tasks).join(
                    domain.review_jobs, domain.review_jobs.c.id == domain.review_tasks.c.job_id,
                ).where(
                    domain.review_tasks.c.status == 'queued',
                    domain.review_jobs.c.workspace_id.in_(allowed_workspaces),
                    or_(domain.review_tasks.c.next_attempt_at.is_(None), domain.review_tasks.c.next_attempt_at <= now),
                ).order_by(
                    domain.review_tasks.c.required.desc(), domain.review_tasks.c.order,
                    domain.review_tasks.c.next_attempt_at.asc().nullsfirst(), domain.review_tasks.c.queued_at, domain.review_tasks.c.id,
                ).with_for_update(of=domain.review_tasks, skip_locked=True).limit(1)).mappings().first()
                if task is None:
                    return None
                task_id = task['id']
                attempt_number = task['attempt_count'] + 1
                connection.execute(insert(domain.review_task_attempts).values(
                    id=uuid4(), task_id=task_id, attempt_number=attempt_number,
                    worker_id=worker_id, worker_profile_id=task['worker_profile_id'],
                    status='running', started_at=now, created_at=now,
                ))
                connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task_id).values(
                    status='running', attempt_count=attempt_number, worker_id=worker_id,
                    lease_expires_at=now + timedelta(seconds=LEASE_SECONDS),
                    started_at=task['started_at'] or now, updated_at=now,
                ))
                connection.execute(update(domain.worker_instances).where(domain.worker_instances.c.id == worker_id).values(
                    status='busy', current_task_id=task_id, last_heartbeat_at=now, updated_at=now,
                ))
                connection.execute(update(domain.review_jobs).where(
                    domain.review_jobs.c.id == task['job_id'], domain.review_jobs.c.status == 'queued',
                ).values(status='running', started_at=now, updated_at=now))
                self._audit(connection, 'review_task.claimed', 'review_task', task_id, metadata={'request_id': str(worker_id), 'attempt_number': attempt_number})
        except FeatureGateError as exc:
            raise ReviewQueueError(exc.status, exc.code, exc.detail) from exc
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id) if task_id else None

    def heartbeat(self, worker_id: str, task_id: str | None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if task_id is None:
                    worker = connection.execute(select(domain.worker_instances).where(
                        domain.worker_instances.c.id == worker_id,
                        domain.worker_instances.c.current_task_id.is_(None),
                    ).with_for_update()).mappings().first()
                    if worker is None:
                        raise ReviewQueueError(409, 'review_worker.not_idle', 'Worker is not idle')
                    connection.execute(update(domain.worker_instances).where(domain.worker_instances.c.id == worker_id).values(
                        status='online', stopped_at=None, last_heartbeat_at=now, updated_at=now,
                    ))
                    current = dict(worker)
                    current.update(status='online', stopped_at=None, last_heartbeat_at=now, updated_at=now)
                    return _jsonable(current)
                task = connection.execute(select(domain.review_tasks).where(
                    domain.review_tasks.c.id == task_id,
                ).with_for_update()).mappings().first()
                if task is None or task['status'] != 'running' or str(task['worker_id']) != str(worker_id):
                    raise ReviewQueueError(409, 'review_task.lease_conflict', 'Worker does not own the running Task')
                connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task_id).values(
                    lease_expires_at=now + timedelta(seconds=LEASE_SECONDS), updated_at=now,
                ))
                connection.execute(update(domain.worker_instances).where(domain.worker_instances.c.id == worker_id).values(
                    last_heartbeat_at=now, updated_at=now,
                ))
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id)

    def _recompute_parent(self, connection, job_id: str, now: datetime) -> None:
        rows = connection.execute(select(domain.review_tasks.c.required, domain.review_tasks.c.status).where(
            domain.review_tasks.c.job_id == job_id,
        )).all()
        if not rows:
            return
        if any(required and status == 'failed' for required, status in rows):
            parent_status = 'partial_failed'
        elif all(status in {'completed', 'failed'} for required, status in rows if required):
            parent_status = 'aggregating'
        elif any(status == 'running' for _, status in rows):
            parent_status = 'running'
        else:
            parent_status = 'queued'
        connection.execute(update(domain.review_jobs).where(domain.review_jobs.c.id == job_id).values(
            status=parent_status, updated_at=now,
        ))

    def _finish_attempt(self, connection, task: dict, status: str, now: datetime, error: str | None = None) -> None:
        connection.execute(update(domain.review_task_attempts).where(
            domain.review_task_attempts.c.task_id == task['id'],
            domain.review_task_attempts.c.attempt_number == task['attempt_count'],
            domain.review_task_attempts.c.status == 'running',
        ).values(status=status, finished_at=now, error=error))

    def _clear_worker(self, connection, task: dict, now: datetime) -> None:
        if task['worker_id']:
            connection.execute(update(domain.worker_instances).where(
                domain.worker_instances.c.id == task['worker_id'],
                domain.worker_instances.c.current_task_id == task['id'],
            ).values(status='online', current_task_id=None, last_heartbeat_at=now, updated_at=now))

    def complete(self, task_id: str, worker_id: str, result: dict[str, Any], raw_output: str | None = None, summary: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                task = connection.execute(select(domain.review_tasks).where(domain.review_tasks.c.id == task_id).with_for_update()).mappings().first()
                if task is None or task['status'] != 'running' or str(task['worker_id']) != str(worker_id):
                    raise ReviewQueueError(409, 'review_task.not_running', 'Task is not running for this Worker')
                self._finish_attempt(connection, task, 'succeeded', now)
                self._clear_worker(connection, task, now)
                connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task_id).values(
                    status='completed', result=result, raw_output=raw_output, summary=summary,
                    worker_id=None, lease_expires_at=None, finished_at=now, updated_at=now,
                ))
                self._recompute_parent(connection, task['job_id'], now)
                self._audit(connection, 'review_task.completed', 'review_task', task_id, metadata={'request_id': request_id})
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id)

    def complete_with_findings(self, task_id: str, worker_id: str, findings: list[dict[str, Any]], result: dict[str, Any], raw_output: str | None = None, summary: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                task = connection.execute(select(domain.review_tasks).where(domain.review_tasks.c.id == task_id).with_for_update()).mappings().first()
                if task is None or task['status'] != 'running' or str(task['worker_id']) != str(worker_id):
                    raise ReviewQueueError(409, 'review_task.not_running', 'Task is not running for this Worker')
                if findings:
                    rows = []
                    for finding in findings:
                        rows.append({
                            'id': uuid4(), 'task_id': task_id,
                            'severity': finding['severity'], 'issue_type': finding['issue_type'],
                            'title': finding['title'], 'path': finding['path'], 'line': finding['line'],
                            'side': finding['side'], 'body': finding['body'], 'suggestion': finding['suggestion'],
                            'translations': finding.get('translations'),
                            'fingerprint': finding['fingerprint'],
                            'possible_duplicate': finding.get('possible_duplicate', False),
                            'created_at': now,
                        })
                    connection.execute(insert(domain.review_task_findings), rows)
                self._finish_attempt(connection, task, 'succeeded', now)
                self._clear_worker(connection, task, now)
                connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task_id).values(
                    status='completed', result=result, raw_output=raw_output, summary=summary,
                    worker_id=None, lease_expires_at=None, finished_at=now, updated_at=now,
                ))
                self._recompute_parent(connection, task['job_id'], now)
                self._audit(connection, 'review_task.completed', 'review_task', task_id, metadata={'request_id': request_id, 'finding_count': len(findings)})
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id)

    def _fail_locked(self, connection, task: dict, worker_id: str | None, error_class: str, error: str, now: datetime) -> None:
        if error_class not in {'transient', 'permanent'}:
            raise ReviewQueueError(400, 'review_task.error_class_invalid', 'error_class must be transient or permanent')
        self._finish_attempt(connection, task, 'failed', now, error)
        self._clear_worker(connection, task, now)
        retry = error_class == 'transient' and task['auto_retry_remaining'] > 0
        values = {
            'status': 'queued' if retry else 'failed',
            'auto_retry_remaining': task['auto_retry_remaining'] - 1 if retry else task['auto_retry_remaining'],
            'next_attempt_at': now if retry else None,
            'last_error_class': error_class, 'last_error': error,
            'worker_id': None, 'lease_expires_at': None,
            'finished_at': None if retry else now, 'updated_at': now,
        }
        connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task['id']).values(**values))
        self._recompute_parent(connection, task['job_id'], now)

    def fail(self, task_id: str, worker_id: str, error_class: str, error: str, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                task = connection.execute(select(domain.review_tasks).where(domain.review_tasks.c.id == task_id).with_for_update()).mappings().first()
                if task is None or task['status'] != 'running' or str(task['worker_id']) != str(worker_id):
                    raise ReviewQueueError(409, 'review_task.not_running', 'Task is not running for this Worker')
                self._fail_locked(connection, task, worker_id, error_class, error, now)
                self._audit(connection, 'review_task.failed', 'review_task', task_id, metadata={'request_id': request_id, 'error_class': error_class})
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id)

    def retry(self, task_id: str, actor: str, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                task = connection.execute(select(domain.review_tasks).where(domain.review_tasks.c.id == task_id).with_for_update()).mappings().first()
                if task is None:
                    raise ReviewQueueError(404, 'review_task.not_found', 'Review Task not found')
                if task['status'] != 'failed':
                    raise ReviewQueueError(409, 'review_task.retry_conflict', 'Only failed Tasks can be retried')
                connection.execute(update(domain.review_tasks).where(domain.review_tasks.c.id == task_id).values(
                    status='queued', auto_retry_remaining=3, next_attempt_at=now,
                    last_error_class=None, last_error=None, finished_at=None, updated_at=now,
                ))
                self._recompute_parent(connection, task['job_id'], now)
                self._audit(connection, 'review_task.retried', 'review_task', task_id, metadata={'request_id': request_id, 'actor': actor})
        except ReviewQueueError:
            raise
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return self.get_task(task_id)

    def reap(self) -> int:
        now = self._now()
        count = 0
        try:
            with self.engine.begin() as connection:
                rows = connection.execute(select(domain.review_tasks).where(
                    domain.review_tasks.c.status == 'running',
                    domain.review_tasks.c.lease_expires_at.is_not(None),
                    domain.review_tasks.c.lease_expires_at < now,
                ).with_for_update(skip_locked=True)).mappings().all()
                for task in rows:
                    self._fail_locked(connection, task, task['worker_id'], 'transient', 'lease_expired', now)
                    self._audit(connection, 'review_task.recovered', 'review_task', task['id'], metadata={'code': 'lease_expired'})
                    count += 1
        except SQLAlchemyError as exc:
            raise ReviewQueueError(503, 'review_queue.storage_unavailable', 'Review queue storage is unavailable') from exc
        return count

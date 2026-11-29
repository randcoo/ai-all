from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.db import schema as domain
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.security import is_stale_pr_event, verify_signature
from app.modules.github_app.validation import validate_host, validate_secret_ref


class UnavailableGitHubClient:
    def issue_installation_token(self, host, app_config_id, installation_id, private_key_ref):
        raise GitHubAppError(503, 'github_app.client_unavailable', 'GitHub client is not configured')

    def validate_pat(self, host, token_secret_ref):
        raise GitHubAppError(503, 'github_app.client_unavailable', 'GitHub client is not configured')


class UnavailableSecretResolver:
    def resolve(self, reference):
        raise GitHubAppError(503, 'github_app.secret_unavailable', 'Secret resolver is not configured')


class GitHubAppService:
    def __init__(self, engine: Engine, client, secret_resolver) -> None:
        self.engine = engine
        self.client = client
        self.secret_resolver = secret_resolver

    def _now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _audit(self, connection, action: str, target_type: str, target_id: str, workspace_id: str | None = None, metadata: dict | None = None) -> None:
        connection.execute(insert(domain.audit_events).values(
            id=uuid4(), workspace_id=workspace_id, actor_type='service', auth_method='system',
            request_id=(metadata or {}).get('request_id') or str(uuid4()), action=action,
            target_type=target_type, target_id=target_id,
            metadata={'workspace_id': workspace_id, **(metadata or {})}, security_class='security',
        ))

    def create_enterprise(self, host: str, display_name: str, request_id: str | None = None) -> dict[str, Any]:
        host = validate_host(host)
        if not display_name:
            raise GitHubAppError(400, 'github_app.name_invalid', 'display_name is required')
        enterprise_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                connection.execute(insert(domain.github_enterprise_instances).values(
                    id=enterprise_id, host=host, display_name=display_name, enabled=True,
                    created_at=now, updated_at=now,
                ))
                self._audit(connection, 'github_app.enterprise_created', 'github_enterprise_instance', str(enterprise_id), metadata={'request_id': request_id})
        except IntegrityError as exc:
            raise GitHubAppError(409, 'github_app.host_conflict', 'GHES host already exists') from exc
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {'id': str(enterprise_id), 'host': host, 'display_name': display_name, 'enabled': True}

    def create_app_config(self, enterprise_id: str, client_id: str, private_key_ref: str, webhook_secret_ref: str, permissions: dict, events: list[str], request_id: str | None = None) -> dict[str, Any]:
        private_key_ref = validate_secret_ref(private_key_ref)
        webhook_secret_ref = validate_secret_ref(webhook_secret_ref)
        if not client_id or not isinstance(permissions, dict) or not isinstance(events, list):
            raise GitHubAppError(400, 'github_app.config_invalid', 'App configuration is invalid')
        config_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(domain.github_enterprise_instances.c.id).where(domain.github_enterprise_instances.c.id == enterprise_id)).first() is None:
                    raise GitHubAppError(404, 'github_app.enterprise_not_found', 'GHES instance not found')
                connection.execute(insert(domain.github_app_config).values(
                    id=config_id, enterprise_instance_id=enterprise_id, client_id=client_id,
                    private_key_secret_ref=private_key_ref, webhook_secret_ref=webhook_secret_ref,
                    permissions=permissions, events=events, enabled=True, created_at=now, updated_at=now,
                ))
                self._audit(connection, 'github_app.config_created', 'github_app_config', str(config_id), metadata={'request_id': request_id})
        except GitHubAppError:
            raise
        except IntegrityError as exc:
            raise GitHubAppError(409, 'github_app.config_conflict', 'App configuration conflicts') from exc
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {
            'id': str(config_id), 'enterprise_id': enterprise_id, 'client_id': client_id,
            'private_key_ref': private_key_ref, 'webhook_secret_ref': webhook_secret_ref,
            'permissions': permissions, 'events': events, 'enabled': True,
        }

    def create_installation(self, enterprise_id: str, app_config_id: str, github_installation_id: int, account_login: str, account_type: str, permissions: dict, request_id: str | None = None) -> dict[str, Any]:
        if type(github_installation_id) is not int or github_installation_id <= 0 or account_type not in {'user', 'organization'}:
            raise GitHubAppError(400, 'github_app.installation_invalid', 'Installation metadata is invalid')
        installation_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                config = connection.execute(select(domain.github_app_config).where(
                    domain.github_app_config.c.id == app_config_id,
                    domain.github_app_config.c.enterprise_instance_id == enterprise_id,
                )).first()
                if config is None:
                    raise GitHubAppError(404, 'github_app.config_not_found', 'App configuration not found')
                connection.execute(insert(domain.github_installations).values(
                    id=installation_id, enterprise_instance_id=enterprise_id, app_config_id=app_config_id,
                    github_installation_id=github_installation_id, account_login=account_login,
                    account_type=account_type, status='active', permissions=permissions,
                    failure_count=0, created_at=now, updated_at=now,
                ))
                self._audit(connection, 'github_app.installation_created', 'github_installation', str(installation_id), metadata={'request_id': request_id})
        except GitHubAppError:
            raise
        except IntegrityError as exc:
            raise GitHubAppError(409, 'github_app.installation_conflict', 'Installation already exists') from exc
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {
            'id': str(installation_id), 'enterprise_id': enterprise_id, 'app_config_id': app_config_id,
            'github_installation_id': github_installation_id, 'account_login': account_login,
            'account_type': account_type, 'status': 'active',
        }

    def issue_token(self, installation_id: str) -> dict[str, Any]:
        try:
            with self.engine.connect() as connection:
                row = connection.execute(select(
                    domain.github_installations, domain.github_enterprise_instances.c.host,
                    domain.github_app_config.c.private_key_secret_ref,
                ).select_from(domain.github_installations)
                    .join(domain.github_enterprise_instances, domain.github_enterprise_instances.c.id == domain.github_installations.c.enterprise_instance_id)
                    .join(domain.github_app_config, domain.github_app_config.c.id == domain.github_installations.c.app_config_id)
                    .where(domain.github_installations.c.id == installation_id)).mappings().first()
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        if row is None or row['status'] != 'active':
            raise GitHubAppError(404, 'github_app.installation_not_found', 'Active Installation not found')
        token, expires_at = self.client.issue_installation_token(
            row['host'], row['app_config_id'], installation_id, row['private_key_secret_ref'],
        )
        try:
            with self.engine.begin() as connection:
                self._audit(connection, 'github_app.token_issued', 'github_installation', installation_id, metadata={'expires_at': expires_at.isoformat()})
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {'token': token, 'expires_at': expires_at}

    def bind_workspace(self, workspace_id: str, installation_id: str, is_primary: bool, request_id: str | None = None) -> dict[str, Any]:
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
                    raise GitHubAppError(404, 'github_app.workspace_not_found', 'Workspace not found')
                installation = connection.execute(select(domain.github_installations).where(
                    domain.github_installations.c.id == installation_id,
                    domain.github_installations.c.status == 'active',
                )).first()
                if installation is None:
                    raise GitHubAppError(404, 'github_app.installation_not_found', 'Active Installation not found')
                if is_primary:
                    connection.execute(update(domain.workspace_github_installations).where(
                        domain.workspace_github_installations.c.workspace_id == workspace_id,
                        domain.workspace_github_installations.c.is_primary.is_(True),
                    ).values(is_primary=False, updated_at=now))
                connection.execute(pg_insert(domain.workspace_github_installations).values(
                    workspace_id=workspace_id, installation_id=installation_id, is_primary=is_primary,
                    status='active', created_at=now, updated_at=now,
                ).on_conflict_do_update(index_elements=[
                    domain.workspace_github_installations.c.workspace_id,
                    domain.workspace_github_installations.c.installation_id,
                ], set_={'is_primary': is_primary, 'status': 'active', 'updated_at': now}))
                self._audit(connection, 'github_app.workspace_bound', 'github_installation', installation_id, workspace_id, {'request_id': request_id, 'is_primary': is_primary})
        except GitHubAppError:
            raise
        except IntegrityError as exc:
            raise GitHubAppError(409, 'github_app.binding_conflict', 'Workspace binding conflicts') from exc
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {'workspace_id': workspace_id, 'installation_id': installation_id, 'is_primary': is_primary, 'status': 'active'}

    def list_bindings(self, workspace_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as connection:
            rows = connection.execute(select(domain.workspace_github_installations).where(
                domain.workspace_github_installations.c.workspace_id == workspace_id,
            ).order_by(domain.workspace_github_installations.c.is_primary.desc())).mappings().all()
        return [{'workspace_id': str(row['workspace_id']), 'installation_id': str(row['installation_id']), 'is_primary': row['is_primary'], 'status': row['status']} for row in rows]

    def create_service_account(self, workspace_id: str, enterprise_id: str, access_mode: str, token_secret_ref: str, created_by: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        token_secret_ref = validate_secret_ref(token_secret_ref)
        if access_mode not in {'service_account_pat', 'read_only'}:
            raise GitHubAppError(400, 'github_app.access_mode_invalid', 'Service Account access mode is invalid')
        connection_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
                    raise GitHubAppError(404, 'github_app.workspace_not_found', 'Workspace not found')
                connection.execute(insert(domain.github_service_account_connections).values(
                    id=connection_id, workspace_id=workspace_id, enterprise_instance_id=enterprise_id,
                    access_mode=access_mode, token_secret_ref=token_secret_ref, status='active',
                    created_by=created_by, created_at=now, updated_at=now,
                ))
                self._audit(connection, 'github_app.service_account_created', 'github_service_account_connection', str(connection_id), workspace_id, {'request_id': request_id})
        except GitHubAppError:
            raise
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {'id': str(connection_id), 'workspace_id': workspace_id, 'enterprise_id': enterprise_id, 'access_mode': access_mode, 'status': 'active'}

    def register_repository(self, workspace_id: str, enterprise_id: str, github_repo_id: int, owner: str, name: str, default_branch: str, access_mode: str, installation_id: str | None = None, service_account_connection_id: str | None = None, request_id: str | None = None) -> dict[str, Any]:
        if type(github_repo_id) is not int or github_repo_id <= 0 or not owner or not name or not default_branch:
            raise GitHubAppError(400, 'github_app.repository_invalid', 'Repository metadata is invalid')
        if access_mode == 'github_app' and (not installation_id or service_account_connection_id):
            raise GitHubAppError(400, 'github_app.access_mode_invalid', 'App mode requires only an Installation')
        if access_mode == 'service_account_pat' and (installation_id or not service_account_connection_id):
            raise GitHubAppError(400, 'github_app.access_mode_invalid', 'PAT mode requires only a Service Account connection')
        if access_mode not in {'github_app', 'service_account_pat', 'read_only'}:
            raise GitHubAppError(400, 'github_app.access_mode_invalid', 'Repository access mode is invalid')
        repository_id = uuid4()
        now = self._now()
        try:
            with self.engine.begin() as connection:
                if connection.execute(select(domain.workspaces.c.id).where(domain.workspaces.c.id == workspace_id)).first() is None:
                    raise GitHubAppError(404, 'github_app.workspace_not_found', 'Workspace not found')
                connection.execute(insert(domain.repositories).values(
                    id=repository_id, workspace_id=workspace_id, enterprise_instance_id=enterprise_id,
                    github_repo_id=github_repo_id, owner=owner, name=name, full_name=f'{owner}/{name}',
                    default_branch=default_branch, access_mode=access_mode,
                    installation_id=installation_id, service_account_connection_id=service_account_connection_id,
                    enabled=True, created_at=now, updated_at=now,
                ))
                self._audit(connection, 'github_app.repository_registered', 'repository', str(repository_id), workspace_id, {'request_id': request_id})
        except GitHubAppError:
            raise
        except IntegrityError as exc:
            raise GitHubAppError(409, 'github_app.repository_conflict', 'Repository registration conflicts') from exc
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        return {
            'id': str(repository_id), 'workspace_id': workspace_id, 'enterprise_id': enterprise_id,
            'github_repo_id': github_repo_id, 'full_name': f'{owner}/{name}', 'access_mode': access_mode,
        }

    def accept_webhook(self, enterprise_id: str, body: bytes, signature: str | None, delivery_id: str, event_type: str, action: str | None) -> dict[str, Any]:
        if not delivery_id or not event_type:
            raise GitHubAppError(400, 'github_app.delivery_invalid', 'Delivery ID and event type are required')
        try:
            with self.engine.connect() as connection:
                config = connection.execute(select(domain.github_app_config).where(
                    domain.github_app_config.c.enterprise_instance_id == enterprise_id,
                    domain.github_app_config.c.enabled.is_(True),
                )).mappings().first()
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc
        if config is None:
            raise GitHubAppError(503, 'github_app.config_unavailable', 'No enabled GitHub App configuration')
        secret = self.secret_resolver.resolve(config['webhook_secret_ref'])
        if isinstance(secret, str):
            secret = secret.encode()
        if not verify_signature(body, signature, secret):
            raise GitHubAppError(401, 'github_app.signature_invalid', 'Webhook signature is invalid')
        try:
            payload = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise GitHubAppError(400, 'github_app.payload_invalid', 'Webhook payload is invalid') from exc
        if not isinstance(payload, dict):
            raise GitHubAppError(400, 'github_app.payload_invalid', 'Webhook payload must be an object')

        now = self._now()
        installation_pk = None
        github_installation_id = payload.get('installation', {}).get('id')
        if type(github_installation_id) is int:
            with self.engine.connect() as connection:
                installation_pk = connection.execute(select(domain.github_installations.c.id).where(
                    domain.github_installations.c.enterprise_instance_id == enterprise_id,
                    domain.github_installations.c.github_installation_id == github_installation_id,
                )).scalar()
        try:
            with self.engine.begin() as connection:
                inserted = connection.execute(pg_insert(domain.github_webhook_events).values(
                    id=uuid4(), delivery_id=delivery_id, enterprise_instance_id=enterprise_id,
                    installation_id=installation_pk, event_type=event_type, action=action,
                    head_sha=payload.get('pull_request', {}).get('head', {}).get('sha'),
                    payload=payload, received_at=now, status='received',
                ).on_conflict_do_nothing(index_elements=[domain.github_webhook_events.c.delivery_id]).returning(domain.github_webhook_events.c.id)).first()
                if inserted is None:
                    existing = connection.execute(select(domain.github_webhook_events).where(
                        domain.github_webhook_events.c.delivery_id == delivery_id,
                    )).mappings().first()
                    return {'delivery_id': delivery_id, 'status': existing['status'], 'duplicate': True}
                inserted_id = inserted[0]

                status = 'ignored'
                if installation_pk:
                    binding = connection.execute(select(domain.workspace_github_installations.c.workspace_id).where(
                        domain.workspace_github_installations.c.installation_id == installation_pk,
                        domain.workspace_github_installations.c.status == 'active',
                    )).mappings().first()
                    if binding:
                        workspace_id = binding['workspace_id']
                        github_repo_id = payload.get('repository', {}).get('id')
                        repository = None
                        if type(github_repo_id) is int:
                            repository = connection.execute(select(domain.repositories.c.id).where(
                                domain.repositories.c.workspace_id == workspace_id,
                                domain.repositories.c.enterprise_instance_id == enterprise_id,
                                domain.repositories.c.github_repo_id == github_repo_id,
                            )).mappings().first()
                        if repository and event_type == 'pull_request' and action in {'opened', 'synchronize', 'reopened'}:
                            pr = payload.get('pull_request', {})
                            pr_number = pr.get('number')
                            head_sha = pr.get('head', {}).get('sha')
                            updated_at = pr.get('updated_at')
                            if type(pr_number) is int and isinstance(head_sha, str) and isinstance(updated_at, str):
                                stored = connection.execute(select(domain.github_pr_state).where(
                                    domain.github_pr_state.c.repository_id == repository['id'],
                                    domain.github_pr_state.c.pr_number == pr_number,
                                )).mappings().first()
                                if stored is None or not is_stale_pr_event(updated_at, stored['updated_at']):
                                    connection.execute(pg_insert(domain.github_pr_state).values(
                                        repository_id=repository['id'], pr_number=pr_number,
                                        head_sha=head_sha, updated_at=now,
                                    ).on_conflict_do_update(index_elements=[
                                        domain.github_pr_state.c.repository_id,
                                        domain.github_pr_state.c.pr_number,
                                    ], set_={'head_sha': head_sha, 'updated_at': now}))
                                    status = 'processed'
                        if repository:
                            connection.execute(update(domain.github_webhook_events).where(
                                domain.github_webhook_events.c.id == inserted_id,
                            ).values(repository_id=repository['id']))
                connection.execute(update(domain.github_webhook_events).where(
                    domain.github_webhook_events.c.id == inserted_id,
                ).values(status=status, processed_at=now))
                self._audit(connection, f'github_app.webhook_{status}', 'github_webhook_event', str(inserted_id), metadata={'request_id': delivery_id, 'event_type': event_type, 'action': action})
                return {'delivery_id': delivery_id, 'status': status, 'duplicate': False}
        except GitHubAppError:
            raise
        except SQLAlchemyError as exc:
            raise GitHubAppError(503, 'github_app.storage_unavailable', 'GitHub App storage is unavailable') from exc

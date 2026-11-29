import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, text

from app.db import schema as domain
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.service import GitHubAppService, UnavailableGitHubClient, UnavailableSecretResolver


class FakeGitHubClient:
    def issue_installation_token(self, host, app_config_id, installation_id, private_key_ref):
        return 'installation-token', datetime.now(timezone.utc) + timedelta(minutes=30)

    def validate_pat(self, host, token_secret_ref):
        return True


class FakeSecretResolver:
    def resolve(self, reference):
        return b'webhook-secret'


def _workspace(engine) -> str:
    workspace_id = str(uuid4())
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(
            id=workspace_id, slug=f"github-{workspace_id}", name="GitHub Test",
        ))
    return workspace_id


def _setup(engine, service, workspace_id):
    enterprise = service.create_enterprise(f'github-{workspace_id}.enterprise.example', 'GHES')
    app = service.create_app_config(
        enterprise['id'], 'client-id', 'k8s://nexa/app-key', 'k8s://nexa/webhook-secret',
        {'contents': 'read', 'pull_requests': 'write'}, ['pull_request'],
    )
    installation = service.create_installation(
        enterprise['id'], app['id'], 1001, 'example-org', 'organization', {'contents': 'read'},
    )
    service.bind_workspace(workspace_id, installation['id'], True)
    return enterprise, app, installation


def test_configuration_binding_token_and_repository_access(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = GitHubAppService(engine, FakeGitHubClient(), FakeSecretResolver())
    enterprise, app, installation = _setup(engine, service, workspace_id)

    token = service.issue_token(installation['id'])
    assert token['token'] == 'installation-token'
    assert 'private_key' not in app and 'webhook_secret' not in app

    second = service.create_installation(enterprise['id'], app['id'], 1002, 'other-org', 'organization', {})
    service.bind_workspace(workspace_id, second['id'], True)
    bindings = service.list_bindings(workspace_id)
    assert sum(item['is_primary'] for item in bindings) == 1
    assert next(item for item in bindings if item['installation_id'] == second['id'])['is_primary'] is True

    repository = service.register_repository(
        workspace_id, enterprise['id'], 2001, 'example-org', 'repository', 'main',
        'github_app', installation_id=installation['id'],
    )
    assert repository['access_mode'] == 'github_app'

    unavailable = GitHubAppService(engine, UnavailableGitHubClient(), FakeSecretResolver())
    with pytest.raises(GitHubAppError) as caught:
        unavailable.issue_token(installation['id'])
    assert caught.value.code == 'github_app.client_unavailable'
    engine.dispose()


def test_webhook_signature_deduplication_routing_and_stale_sha(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = GitHubAppService(engine, FakeGitHubClient(), FakeSecretResolver())
    enterprise, app, installation = _setup(engine, service, workspace_id)
    service.register_repository(
        workspace_id, enterprise['id'], 2001, 'example-org', 'repository', 'main',
        'github_app', installation_id=installation['id'],
    )

    def payload(head_sha, updated_at):
        return {
            'installation': {'id': 1001},
            'repository': {'id': 2001, 'full_name': 'example-org/repository'},
            'pull_request': {'number': 7, 'head': {'sha': head_sha}, 'updated_at': updated_at},
        }

    def deliver(delivery_id, data, signature=None):
        body = json.dumps(data, separators=(',', ':')).encode()
        signature = signature or 'sha256=' + hmac.new(b'webhook-secret', body, hashlib.sha256).hexdigest()
        return service.accept_webhook(enterprise['id'], body, signature, delivery_id, 'pull_request', 'synchronize')

    first = deliver('delivery-1', payload('a' * 40, '2026-11-29T10:00:00Z'))
    assert first['status'] == 'processed'
    duplicate = deliver('delivery-1', payload('a' * 40, '2026-11-29T10:00:00Z'))
    assert duplicate['duplicate'] is True

    stale = deliver('delivery-2', payload('b' * 40, '2026-11-29T09:59:59Z'))
    assert stale['status'] == 'ignored'
    with engine.connect() as connection:
        stored = connection.execute(text('SELECT head_sha FROM agent_runner.github_pr_state')).scalar()
    assert stored == 'a' * 40

    with pytest.raises(GitHubAppError) as invalid:
        deliver('delivery-3', payload('c' * 40, '2026-11-29T10:01:00Z'), 'sha256=bad')
    assert invalid.value.status == 401
    with engine.connect() as connection:
        count = connection.execute(text('SELECT count(*) FROM integrations.github_webhook_events')).scalar()
    assert count == 2
    engine.dispose()


def test_unbound_installation_is_ignored(migrated_database) -> None:
    engine = create_engine(migrated_database)
    service = GitHubAppService(engine, FakeGitHubClient(), FakeSecretResolver())
    enterprise = service.create_enterprise(f'github-unbound-{uuid4()}.example.com', 'GHES')
    app = service.create_app_config(enterprise['id'], 'client-id', 'k8s://nexa/app-key', 'k8s://nexa/webhook-secret', {}, [])
    service.create_installation(enterprise['id'], app['id'], 9999, 'unbound', 'organization', {})
    body = json.dumps({'installation': {'id': 9999}}).encode()
    signature = 'sha256=' + hmac.new(b'webhook-secret', body, hashlib.sha256).hexdigest()
    result = service.accept_webhook(enterprise['id'], body, signature, 'delivery-unbound', 'installation', 'created')
    assert result['status'] == 'ignored'
    engine.dispose()

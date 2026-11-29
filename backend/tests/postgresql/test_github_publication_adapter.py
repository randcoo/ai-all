from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from app.modules.agent_runner.publication_contracts import PublicationError
from app.modules.agent_runner.github_publication_adapter import GhesPublicationAdapter
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.service import GitHubAppService
from test_github_app import FakeGitHubClient, FakeSecretResolver, _setup, _workspace


class FakeHttpClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, *, token, payload=None):
        self.calls.append((method, url, token, payload))
        status, data = self.responses.pop(0)
        return status, data


class FailingGitHubClient(FakeGitHubClient):
    def issue_installation_token(self, host, app_config_id, installation_id, private_key_ref):
        raise GitHubAppError(503, "github_app.client_unavailable", "Client unavailable")


def _app_repository(engine, service, workspace_id):
    enterprise, app, installation = _setup(engine, service, workspace_id)
    repository = service.register_repository(
        workspace_id, enterprise["id"], int(workspace_id.replace("-", "")[:12], 16),
        "example-org", "repository", "main", "github_app",
        installation_id=installation["id"],
    )
    return enterprise, installation, repository


def test_app_adapter_uses_ghes_host_and_installation_token(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = GitHubAppService(engine, FakeGitHubClient(), FakeSecretResolver())
    enterprise, installation, repository = _app_repository(engine, service, workspace_id)
    http = FakeHttpClient([
        (200, {"head": {"sha": "a" * 40}, "user": {"login": "author"}}),
        (201, {"id": 10, "html_url": "https://ghes.example/comment/10"}),
    ])
    adapter = GhesPublicationAdapter(engine, service, FakeSecretResolver(), http)
    pull_request = adapter.get_pull_request(repository["id"], 7)
    assert pull_request["head_sha"] == "a" * 40
    assert pull_request["author"] == "author"
    comment = adapter.create_inline_comment(
        repository["id"], 7, "a" * 40, "src/a.py", 4, "RIGHT", "body",
    )
    assert comment == {"id": 10, "html_url": "https://ghes.example/comment/10"}
    assert http.calls[0][1] == f"https://{enterprise['host']}/api/v3/repos/example-org/repository/pulls/7"
    assert http.calls[0][2] == "installation-token"
    assert http.calls[1][3]["side"] == "RIGHT"
    engine.dispose()


def test_service_account_adapter_resolves_explicit_pat(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = GitHubAppService(engine, FakeGitHubClient(), FakeSecretResolver())
    enterprise = service.create_enterprise(f"github-{workspace_id}.enterprise.example", "GHES")
    account = service.create_service_account(
        workspace_id, enterprise["id"], "service_account_pat", "secret://github/pat", None,
    )
    repository = service.register_repository(
        workspace_id, enterprise["id"], int(workspace_id.replace("-", "")[:12], 16),
        "example-org", "repository", "main", "service_account_pat",
        service_account_connection_id=account["id"],
    )
    resolver = FakeSecretResolver()
    resolver.resolve = lambda reference: "service-account-token"
    http = FakeHttpClient([(200, {"login": "bot"})])
    adapter = GhesPublicationAdapter(engine, service, resolver, http)
    assert adapter.get_authenticated_user(repository["id"]) == "bot"
    assert http.calls[0][2] == "service-account-token"
    engine.dispose()


def test_app_token_failure_does_not_fall_back(migrated_database) -> None:
    engine = create_engine(migrated_database)
    workspace_id = _workspace(engine)
    service = GitHubAppService(engine, FailingGitHubClient(), FakeSecretResolver())
    enterprise, installation, repository = _app_repository(engine, service, workspace_id)
    http = FakeHttpClient([])
    adapter = GhesPublicationAdapter(engine, service, FakeSecretResolver(), http)
    with pytest.raises(PublicationError) as caught:
        adapter.get_pull_request(repository["id"], 7)
    assert caught.value.code == "github_app.client_unavailable"
    assert http.calls == []
    engine.dispose()

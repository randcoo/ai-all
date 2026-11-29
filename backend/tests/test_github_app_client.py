import base64
from datetime import datetime, timezone
import json

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.modules.agent_runner.github_publication_adapter import (
    UrllibGitHubClient,
    _NoRedirect,
)
from app.modules.agent_runner.publication_contracts import PublicationError
from app.modules.github_app.client import GitHubAppClient
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.secrets import EnvironmentSecretResolver


class FakeHttp:
    def __init__(self, status=201, data=None):
        self.status = status
        self.data = data or {}
        self.calls = []

    def request(self, method, url, *, token, payload=None):
        self.calls.append((method, url, token, payload))
        return self.status, self.data


def test_installation_token_uses_valid_rs256_jwt() -> None:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )

    class Resolver:
        def resolve(self, reference):
            return pem

    http = FakeHttp(data={"token": "installation-token", "expires_at": "2026-11-30T00:00:00Z"})
    client = GitHubAppClient(None, Resolver(), http)
    client._config = lambda app_config_id: "client-id"
    client._installation_number = lambda app_config_id, installation_id: 12345
    token, expires_at = client.issue_installation_token(
        "ghe.example.com", "app-config", "installation-pk", "file:///key.pem"
    )
    assert token == "installation-token"
    assert http.calls[0][1].endswith('/app/installations/12345/access_tokens')
    assert expires_at == datetime(2026, 11, 30, tzinfo=timezone.utc)
    jwt = http.calls[0][2]
    header, payload, signature = jwt.split(".")
    signing_input = f"{header}.{payload}".encode()
    decoded_signature = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    private.public_key().verify(
        decoded_signature,
        signing_input,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    assert claims["iss"] == "client-id"
    assert 300 < claims["exp"] - claims["iat"] <= 600


def test_environment_secret_resolver_reads_env_and_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("NEXA_TEST_GITHUB_SECRET", "secret-value")
    secret_file = tmp_path / "secret"
    secret_file.write_bytes(b"file-secret")
    resolver = EnvironmentSecretResolver()
    assert resolver.resolve("env://NEXA_TEST_GITHUB_SECRET") == b"secret-value"
    assert resolver.resolve(f"file://{secret_file}") == b"file-secret"
    with pytest.raises(GitHubAppError):
        resolver.resolve("env://NEXA_MISSING_GITHUB_SECRET")
    with pytest.raises(GitHubAppError):
        resolver.resolve("k8s://unsupported/secret")


class FakeResponse:
    def __init__(self, body: bytes, status=200):
        self.body = body
        self.status = status

    def read(self, size):
        return self.body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(request)
        if self.error:
            raise self.error
        return self.response


def test_urllib_client_sends_bearer_token_without_url_credentials(monkeypatch) -> None:
    opener = FakeOpener(FakeResponse(b'{"login":"bot"}'))
    monkeypatch.setattr("app.modules.agent_runner.github_publication_adapter.build_opener", lambda handler: opener)
    status, data = UrllibGitHubClient().request(
        "GET", "https://ghe.example.com/api/v3/user", token="secret-token"
    )
    assert status == 200 and data == {"login": "bot"}
    request = opener.requests[0]
    assert request.full_url == "https://ghe.example.com/api/v3/user"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert "secret-token" not in request.full_url


def test_urllib_client_maps_transport_and_size_failures(monkeypatch) -> None:
    from urllib.error import URLError

    opener = FakeOpener(error=URLError("offline"))
    monkeypatch.setattr("app.modules.agent_runner.github_publication_adapter.build_opener", lambda handler: opener)
    with pytest.raises(PublicationError) as transport:
        UrllibGitHubClient().request("GET", "https://ghe.example.com/api/v3/user", token="token")
    assert transport.value.transient is True

    opener = FakeOpener(FakeResponse(b"x" * 2_000_001))
    monkeypatch.setattr("app.modules.agent_runner.github_publication_adapter.build_opener", lambda handler: opener)
    with pytest.raises(PublicationError) as size:
        UrllibGitHubClient().request("GET", "https://ghe.example.com/api/v3/user", token="token")
    assert size.value.code == "github.response_too_large"
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.example") is None

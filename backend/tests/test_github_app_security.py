import hashlib
import hmac
from datetime import datetime, timezone

import pytest

from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.security import is_stale_pr_event, verify_signature
from app.modules.github_app.validation import validate_host, validate_secret_ref


def test_host_validation_rejects_public_github_and_bad_hosts() -> None:
    assert validate_host('github.enterprise.example') == 'github.enterprise.example'
    with pytest.raises(GitHubAppError) as public:
        validate_host('github.com')
    assert public.value.code == 'github_app.public_host_forbidden'
    with pytest.raises(GitHubAppError):
        validate_host('https://github.enterprise.example')


def test_secret_references_reject_raw_material() -> None:
    assert validate_secret_ref('k8s://nexa/github-app-private-key') == 'k8s://nexa/github-app-private-key'
    assert validate_secret_ref('env://NEXA_GITHUB_APP_KEY') == 'env://NEXA_GITHUB_APP_KEY'
    assert validate_secret_ref('file:///run/secrets/github-app-key') == 'file:///run/secrets/github-app-key'
    for value in ('-----BEGIN PRIVATE KEY-----', 'ghp_raw_token', 'plain-secret'):
        with pytest.raises(GitHubAppError):
            validate_secret_ref(value)


def test_hmac_verification_uses_raw_bytes_and_constant_time_compare() -> None:
    body = b'{"action":"opened"}'
    secret = b'webhook-secret'
    signature = 'sha256=' + hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert verify_signature(body, signature, secret) is True
    assert verify_signature(body + b' ', signature, secret) is False
    assert verify_signature(body, 'sha256=bad', secret) is False
    assert verify_signature(body, None, secret) is False


def test_stale_pr_event_uses_event_timestamp() -> None:
    stored = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
    assert is_stale_pr_event('2026-11-29T09:59:59Z', stored) is True
    assert is_stale_pr_event('2026-11-29T10:00:00Z', stored) is True
    assert is_stale_pr_event('2026-11-29T10:00:01Z', stored) is False
    assert is_stale_pr_event('invalid', stored) is True

from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import time
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.validation import validate_host


class GitHubAppClient:
    def __init__(self, engine: Engine, secret_resolver: Any, http_client: Any) -> None:
        self.engine = engine
        self.secret_resolver = secret_resolver
        self.http_client = http_client

    def _config(self, app_config_id: str) -> str:
        try:
            with self.engine.connect() as connection:
                client_id = connection.execute(
                    select(domain.github_app_config.c.client_id).where(
                        domain.github_app_config.c.id == app_config_id,
                        domain.github_app_config.c.enabled.is_(True),
                    )
                ).scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise GitHubAppError(
                503, "github_app.storage_unavailable", "GitHub App storage is unavailable"
            ) from exc
        if not client_id:
            raise GitHubAppError(
                404, "github_app.config_not_found", "Enabled GitHub App config not found"
            )
        return client_id

    def _installation_number(self, app_config_id: str, installation_id: str) -> int:
        try:
            with self.engine.connect() as connection:
                number = connection.execute(
                    select(domain.github_installations.c.github_installation_id).where(
                        domain.github_installations.c.id == installation_id,
                        domain.github_installations.c.app_config_id == app_config_id,
                    )
                ).scalar_one_or_none()
        except SQLAlchemyError as exc:
            raise GitHubAppError(
                503, "github_app.storage_unavailable", "GitHub App storage is unavailable"
            ) from exc
        if number is None:
            raise GitHubAppError(
                404, "github_app.installation_not_found", "GitHub Installation not found"
            )
        return number

    def issue_installation_token(
        self,
        host: str,
        app_config_id: str,
        installation_id: str,
        private_key_ref: str,
    ) -> tuple[str, datetime]:
        host = validate_host(host)
        client_id = self._config(app_config_id)
        installation_number = self._installation_number(app_config_id, installation_id)
        private_key = self.secret_resolver.resolve(private_key_ref)
        try:
            key = serialization.load_pem_private_key(private_key, password=None)
            now = int(time.time())
            header = base64.urlsafe_b64encode(
                b'{"alg":"RS256","typ":"JWT"}'
            ).decode("ascii").rstrip("=")
            payload = base64.urlsafe_b64encode(
                json.dumps(
                    {"iss": client_id, "iat": now - 60, "exp": now + 540},
                    separators=(",", ":"),
                ).encode("ascii")
            ).decode("ascii").rstrip("=")
            signing_input = f"{header}.{payload}".encode("ascii")
            signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
            jwt = (
                signing_input.decode("ascii")
                + "."
                + base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
            )
        except Exception as exc:
            raise GitHubAppError(
                503,
                "github_app.private_key_invalid",
                "GitHub App private key is invalid",
            ) from exc
        try:
            status, data = self.http_client.request(
                "POST",
                f"https://{host}/api/v3/app/installations/{installation_number}/access_tokens",
                token=jwt,
                payload={},
            )
        except GitHubAppError:
            raise
        except Exception as exc:
            raise GitHubAppError(
                502,
                "github_app.transport_failed",
                "GitHub App token request failed",
            ) from exc
        if status >= 400:
            raise GitHubAppError(
                429 if status == 429 else 502 if status >= 500 else 403,
                "github_app.token_issuance_failed",
                "GitHub App token issuance failed",
            )
        try:
            token = data["token"]
            expires_at = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError) as exc:
            raise GitHubAppError(
                502,
                "github_app.invalid_response",
                "GitHub App returned invalid token data",
            ) from exc
        if not isinstance(token, str) or not token:
            raise GitHubAppError(
                502,
                "github_app.invalid_response",
                "GitHub App returned invalid token data",
            )
        return token, expires_at

    def validate_pat(self, host: str, token_secret_ref: str) -> bool:
        host = validate_host(host)
        token_value = self.secret_resolver.resolve(token_secret_ref)
        try:
            token = token_value.decode("utf-8") if isinstance(token_value, bytes) else token_value
        except UnicodeDecodeError as exc:
            raise GitHubAppError(
                503, "github_app.secret_unavailable", "Service Account Secret is invalid"
            ) from exc
        if not isinstance(token, str) or not token:
            raise GitHubAppError(
                503, "github_app.secret_unavailable", "Service Account Secret is invalid"
            )
        try:
            status, _ = self.http_client.request(
                "GET", f"https://{host}/api/v3/user", token=token
            )
        except Exception as exc:
            raise GitHubAppError(
                502,
                "github_app.transport_failed",
                "GitHub PAT validation failed",
            ) from exc
        return status == 200

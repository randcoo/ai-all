from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, text

import app.main as main
import app.core.security as security
import app.modules.provider_credentials.router as credential_router
from app.db import schema as domain
from app.modules.provider_credentials.kek import LocalKekProvider
from app.modules.provider_credentials.service import CredentialService


PREFIX = "/api/integrations/v1/provider-credentials"


class AcceptingValidator:
    def validate(self, provider_code: str, secret: str) -> None:
        return None


def test_credential_api_with_postgresql(monkeypatch, migrated_database) -> None:
    engine = create_engine(migrated_database)
    user_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d60"
    with engine.begin() as connection:
        connection.execute(insert(domain.users).values(
            id=user_id, email="credential-api@example.com", display_name="Credential API",
        ))
    service = CredentialService(
        engine,
        LocalKekProvider(key=bytes(range(32)), ref="local", version="1"),
        AcceptingValidator(),
    )
    monkeypatch.setattr(main, "API_KEY", "test-key")
    monkeypatch.setattr(security, "API_KEY", "test-key")
    monkeypatch.setenv("BOOTSTRAP_USER_ID", user_id)
    monkeypatch.setattr(main, "WORKER_ENABLED", False)
    monkeypatch.setattr(main, "GITHUB_POLL_ENABLED", False)
    monkeypatch.setattr(main, "init_db", lambda: None)
    monkeypatch.setattr(main, "requeue_running_jobs", lambda: None)
    monkeypatch.setattr(main, "recover_interrupted_publications", lambda: None)
    main.app.dependency_overrides[credential_router.get_credential_service] = lambda: service
    headers = {"X-API-Key": "test-key"}
    try:
        with TestClient(main.app) as client:
            created = client.post(PREFIX, json={"provider": "qoder", "secret": "sk-api-secret"}, headers=headers)
            assert created.status_code == 200
            assert "secret" not in created.json()
            credential_id = created.json()["id"]

            rotated = client.post(f"{PREFIX}/rotate", json={"provider": "qoder", "secret": "sk-api-rotated"}, headers=headers)
            assert rotated.status_code == 200
            assert rotated.json()["version"] == 2

            listed = client.get(PREFIX, params={"provider": "qoder"}, headers=headers)
            assert listed.status_code == 200
            assert [item["version"] for item in listed.json()] == [2, 1]
            assert listed.json()[1]["status"] == "decrypt_only"

            detail = client.get(f"{PREFIX}/{credential_id}", headers=headers)
            assert detail.status_code == 200
            assert not {"secret", "ciphertext", "nonce", "wrapped_dek", "dek_id"} & detail.json().keys()

            revoked = client.post(f"{PREFIX}/{rotated.json()['id']}/revoke", headers=headers)
            assert revoked.status_code == 200
            assert revoked.json()["status"] == "revoked"

        with engine.connect() as connection:
            audit_text = connection.execute(text(
                "SELECT metadata::text FROM platform.audit_events WHERE target_type = 'provider_credential'"
            )).scalars().all()
        assert audit_text
        assert all("sk-api-secret" not in item and "sk-api-rotated" not in item for item in audit_text)
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()

from uuid import uuid4

import pytest
from sqlalchemy import create_engine, insert, text

from app.db import schema as domain
from app.modules.agent_runner import review_repository
from app.modules.agent_runner.review_queue import ReviewQueueError
from app.modules.github_app.service import GitHubAppService


class FakeQueue:
    def __init__(self, job):
        self.job = job

    def get_job(self, job_id):
        return self.job


def _setup(engine):
    ids = {name: str(uuid4()) for name in ("workspace", "enterprise_a", "enterprise_b", "config_a", "config_b", "installation_a", "installation_b", "repository")}
    with engine.begin() as connection:
        connection.execute(insert(domain.workspaces).values(id=ids["workspace"], slug=f"git-{ids['workspace']}", name="Git"))
        for suffix in ("a", "b"):
            connection.execute(insert(domain.github_enterprise_instances).values(
                id=ids[f"enterprise_{suffix}"], host=f"ghes-{suffix}-{ids['workspace'][:8]}.internal", display_name=f"GHES {suffix}",
            ))
            connection.execute(insert(domain.github_app_config).values(
                id=ids[f"config_{suffix}"], enterprise_instance_id=ids[f"enterprise_{suffix}"],
                client_id=f"client-{suffix}", private_key_secret_ref="env://PRIVATE_KEY",
                webhook_secret_ref="env://WEBHOOK_SECRET", permissions={}, events=[],
            ))
            connection.execute(insert(domain.github_installations).values(
                id=ids[f"installation_{suffix}"], enterprise_instance_id=ids[f"enterprise_{suffix}"],
                app_config_id=ids[f"config_{suffix}"], github_installation_id=1 if suffix == "a" else 2,
                account_login="owner", account_type="organization", status="active", permissions={},
            ))
        connection.execute(insert(domain.workspace_github_installations).values(
            workspace_id=ids["workspace"], installation_id=ids["installation_a"], is_primary=True, status="active",
        ))
        connection.execute(insert(domain.repositories).values(
            id=ids["repository"], workspace_id=ids["workspace"], enterprise_instance_id=ids["enterprise_b"],
            github_repo_id=7, owner="owner", name="repository", full_name="owner/repository",
            default_branch="main", access_mode="github_app", installation_id=ids["installation_b"],
        ))
    return ids


def _job(ids):
    return {
        "repository_id": ids["repository"], "workspace_id": ids["workspace"],
        "request_snapshot": {"repository": "owner/repository"}, "pr_number": 7, "head_sha": "a" * 40,
    }


def test_repository_token_requires_matching_enterprise_and_installation(migrated_database, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    engine = create_engine(migrated_database)
    ids = _setup(engine)
    calls = []

    def issue_token(self, installation_id):
        calls.append(installation_id)
        return {"token": "secret", "expires_at": None}

    monkeypatch.setattr(GitHubAppService, "issue_token", issue_token)
    monkeypatch.setattr(review_repository, "_run", lambda *args, **kwargs: "a" * 40)
    prefix = ids["workspace"][:8]
    monkeypatch.setenv("NEXA_GITHUB_GIT_ALLOWED_HOSTS", f"ghes-a-{prefix}.internal,ghes-b-{prefix}.internal")
    with pytest.raises(ReviewQueueError) as caught:
        review_repository.prepare_task_repository(engine, FakeQueue(_job(ids)), {"job_id": "job"}, tmp_path / "repo")
    assert caught.value.code == "execution.github_binding_mismatch"
    assert calls == []

    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE agent_runner.repositories SET enterprise_instance_id = :enterprise, installation_id = :installation WHERE id = :id"
        ), {"enterprise": ids["enterprise_a"], "installation": ids["installation_a"], "id": ids["repository"]})
    monkeypatch.setenv("NEXA_GITHUB_GIT_ALLOWED_HOSTS", f"ghes-a-{ids['workspace'][:8]}.internal")
    review_repository.prepare_task_repository(engine, FakeQueue(_job(ids)), {"job_id": "job"}, tmp_path / "repo")
    assert calls == [ids["installation_a"]]
    engine.dispose()


def test_ghes_git_host_requires_operator_allowlist(migrated_database, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    engine = create_engine(migrated_database)
    ids = _setup(engine)
    with engine.begin() as connection:
        connection.execute(text(
            "UPDATE agent_runner.repositories SET enterprise_instance_id = :enterprise, installation_id = :installation WHERE id = :id"
        ), {"enterprise": ids["enterprise_a"], "installation": ids["installation_a"], "id": ids["repository"]})
    monkeypatch.delenv("NEXA_GITHUB_GIT_ALLOWED_HOSTS", raising=False)
    with pytest.raises(ReviewQueueError) as caught:
        review_repository.prepare_task_repository(engine, FakeQueue(_job(ids)), {"job_id": "job"}, tmp_path / "repo")
    assert caught.value.code == "execution.github_host_not_allowed"
    engine.dispose()

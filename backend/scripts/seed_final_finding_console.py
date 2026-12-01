import os
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import insert

from app.db import schema as domain


WORKSPACE_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d40"
USER_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d41"
ENTERPRISE_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d42"
REPOSITORY_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d43"
JOB_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d44"
FINDING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d45"


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    now = datetime.now(timezone.utc)
    rows = [
        (domain.workspaces, dict(id=WORKSPACE_ID, slug="console-acceptance", name="Console acceptance")),
        (domain.users, dict(id=USER_ID, email="console-acceptance@example.com", display_name="Console acceptance")),
        (domain.github_enterprise_instances, dict(id=ENTERPRISE_ID, host="console-acceptance.example.com", display_name="Acceptance GHES")),
        (domain.repositories, dict(id=REPOSITORY_ID, workspace_id=WORKSPACE_ID, enterprise_instance_id=ENTERPRISE_ID, github_repo_id=9901, owner="example", name="repository", full_name="example/repository", default_branch="main", access_mode="read_only")),
        (domain.review_jobs, dict(id=JOB_ID, workspace_id=WORKSPACE_ID, repository_id=REPOSITORY_ID, pr_number=9, base_branch="main", head_sha="b" * 40, mode="standard", source="api", status="completed", review_status="awaiting_review", synthesis_status="succeeded", request_snapshot={}, config_snapshot={}, summary="Acceptance fixture", queued_at=now, finished_at=now)),
        (domain.findings, dict(id=FINDING_ID, job_id=JOB_ID, source_type="manual", evidence=[], severity="p1", issue_type="correctness", fingerprint="acceptance-finding", title="Reject expired tokens", path="src/auth.py", line=42, side="right", body="Expired tokens are accepted.", suggestion="Check the expiry before refresh.", status="pending", reviewer_note=None, translations={"zh": {"title": "拒绝过期令牌", "body": "接受了过期令牌。", "suggestion": "刷新前检查过期时间。"}, "ko": {"title": "만료 토큰 거부", "body": "만료 토큰이 허용됩니다.", "suggestion": "갱신 전 만료 시간을 확인하세요."}})),
    ]
    with engine.begin() as connection:
        for table, values in rows:
            statement = insert(table).values(**values, created_at=now, updated_at=now)
            updates = {key: value for key, value in values.items() if key != "id"}
            updates["updated_at"] = now
            connection.execute(statement.on_conflict_do_update(index_elements=[table.c.id], set_=updates))
    engine.dispose()
    print(FINDING_ID)


if __name__ == "__main__":
    main()

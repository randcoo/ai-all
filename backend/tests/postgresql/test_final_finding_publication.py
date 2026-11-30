from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
import json
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, insert, text

from app.db import schema as domain
from app.modules.agent_runner.final_findings import FinalFindingService
from app.modules.agent_runner.final_finding_publication import (
    FinalFindingPublicationService,
    PublicationError,
)
from app.modules.agent_runner.publication_contracts import final_finding_publication_marker
from test_review_synthesis import FakeAdapter, _engine, _setup_synthesis


pytestmark = pytest.mark.usefixtures("enable_execution_gates")


class FakeGitHubAdapter:
    def __init__(self):
        self.calls = []
        self.comment = {"id": 100, "html_url": "https://ghes.example/comment/100"}
        self.review = {"id": 200, "html_url": "https://ghes.example/review/200"}
        self.existing_comment = None
        self.existing_review = None
        self.head_sha = None
        self.author = "author"
        self.create_error = None

    def get_pull_request(self, repository_id, pr_number):
        self.calls.append(("get_pull_request", repository_id, pr_number))
        return {"head_sha": self.head_sha, "author": self.author}

    def get_authenticated_user(self, repository_id):
        self.calls.append(("get_authenticated_user", repository_id))
        return "bot"

    def find_comment_by_marker(self, repository_id, pr_number, marker):
        self.calls.append(("find_comment_by_marker", repository_id, pr_number, marker))
        return self.existing_comment

    def find_review_by_marker(self, repository_id, pr_number, marker):
        self.calls.append(("find_review_by_marker", repository_id, pr_number, marker))
        return self.existing_review

    def create_inline_comment(self, repository_id, pr_number, commit_id, path, line, side, body):
        self.calls.append(("create_inline_comment", repository_id, pr_number, commit_id, path, line, side, body))
        if self.create_error is not None:
            raise self.create_error
        return self.comment

    def create_review(self, repository_id, pr_number, commit_id, body, event):
        self.calls.append(("create_review", repository_id, pr_number, commit_id, body, event))
        return self.review


@pytest.fixture(autouse=True)
def clean_publication_state(migrated_database):
    engine = _engine(migrated_database)

    def clean():
        with engine.begin() as connection:
            connection.execute(delete(domain.finding_publication_attempts))
            connection.execute(delete(domain.review_synthesis_decisions))
            connection.execute(delete(domain.findings))
            connection.execute(delete(domain.review_task_attempts))
            connection.execute(text('UPDATE integrations.worker_instances SET current_task_id = NULL'))
            connection.execute(delete(domain.review_tasks))
            connection.execute(delete(domain.review_jobs))
            connection.execute(delete(domain.review_plan_items))
            connection.execute(delete(domain.review_plans))
            connection.execute(delete(domain.worker_instances))
            connection.execute(delete(domain.provider_credentials))

    clean()
    yield
    clean()
    engine.dispose()


def _approved_finding(engine, tmp_path):
    synthesis_adapter = FakeAdapter({})
    synthesis, queue, credentials, ids, job, worker, repository, raw_id, final_id = _setup_synthesis(
        engine, tmp_path, synthesis_adapter,
    )
    synthesis.synthesize(job['id'], ids['model'], ids['prompt_version'], repository)
    findings = FinalFindingService(engine)
    current = findings.get(final_id)
    findings.decide(final_id, ids['user'], 'approved', 'Confirmed', current['etag'])
    github = FakeGitHubAdapter()
    github.head_sha = job['head_sha']
    publisher = FinalFindingPublicationService(engine, github)
    return publisher, github, findings, ids, job, final_id


def test_pending_finding_is_not_published(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.findings SET status = 'pending' WHERE id = :id"), {'id': final_id})
    with pytest.raises(PublicationError) as caught:
        publisher.publish(final_id, ids['user'], 'en')
    assert caught.value.code == 'publication.not_approved'
    assert github.calls == []
    engine.dispose()


def test_published_finding_is_idempotent(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    publisher.publish(final_id, ids['user'], 'en')
    call_count = len(github.calls)
    result = publisher.publish(final_id, ids['user'], 'en')
    assert result['already_published'] is True
    assert len(github.calls) == call_count
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.finding_publication_attempts')).scalar() == 1
    engine.dispose()


def test_marker_preflight_recovers_existing_comment(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    github.existing_comment = {'id': 101, 'html_url': 'https://ghes.example/comment/101'}
    result = publisher.publish(final_id, ids['user'], 'en')
    assert result['github_comment_id'] == 101
    assert not any(call[0] == 'create_inline_comment' for call in github.calls)
    engine.dispose()


def test_failed_publication_can_be_retried_with_new_attempt(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    github.create_error = PublicationError(429, 'github.rate_limited', 'Rate limited', transient=True)
    with pytest.raises(PublicationError):
        publisher.publish(final_id, ids['user'], 'en')
    assert findings.get(final_id)['status'] == 'failed'
    with pytest.raises(PublicationError) as ordinary:
        publisher.publish(final_id, ids['user'], 'en')
    assert ordinary.value.code == 'publication.not_approved'
    github.create_error = None
    result = publisher.retry_failed(job['id'], ids['user'], 'en')
    assert result['retried'] == 1
    assert findings.get(final_id)['status'] == 'published'
    attempts = publisher.status(final_id)['attempts']
    assert [attempt['attempt_number'] for attempt in attempts] == [2, 1]
    assert attempts[0]['status'] == 'succeeded' and attempts[1]['status'] == 'failed'
    engine.dispose()


def test_head_mismatch_fails_without_posting(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    github.head_sha = 'b' * 40
    with pytest.raises(PublicationError) as caught:
        publisher.publish(final_id, ids['user'], 'en')
    assert caught.value.code == 'publication.head_mismatch'
    assert not any(call[0] == 'create_inline_comment' for call in github.calls)
    assert findings.get(final_id)['publish_error'] == 'publication.head_mismatch'
    engine.dispose()


def test_concurrent_publish_creates_one_attempt(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(publisher.publish, final_id, ids['user'], 'en') for _ in range(2)]
        outcomes = []
        for future in futures:
            try:
                outcomes.append(future.result(timeout=5))
            except PublicationError as exc:
                outcomes.append(exc)
    assert sum(isinstance(outcome, dict) and outcome.get('status') == 'published' for outcome in outcomes) == 2
    assert sum(isinstance(outcome, PublicationError) for outcome in outcomes) == 0
    assert sum(isinstance(outcome, dict) and outcome.get('already_published') is False for outcome in outcomes) == 1
    assert sum(isinstance(outcome, dict) and outcome.get('already_published') is True for outcome in outcomes) == 1
    assert sum(call[0] == 'create_inline_comment' for call in github.calls) == 1
    with engine.connect() as connection:
        assert connection.execute(text('SELECT count(*) FROM agent_runner.finding_publication_attempts')).scalar() == 1
    engine.dispose()


def test_self_authored_request_changes_falls_back_once(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    current = findings.get(final_id)
    findings.decide(final_id, ids['user'], 'request_changes', 'Fix this', current['etag'])
    github.author = 'BOT'
    result = publisher.request_changes(job['id'], ids['user'], 'en')
    assert result['event'] == 'COMMENT'
    assert result['fallback'] == 'self_authored_comment'
    duplicate = publisher.request_changes(job['id'], ids['user'], 'en')
    assert duplicate['already_requested'] is True
    assert sum(call[0] == 'create_review' for call in github.calls) == 1
    engine.dispose()


def test_stale_publishing_attempt_is_recovered_and_retryable(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    stale = datetime.now(timezone.utc) - timedelta(minutes=10)
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.findings SET status = 'publishing' WHERE id = :id"), {'id': final_id})
        connection.execute(text('''
            INSERT INTO agent_runner.finding_publication_attempts
            (id, finding_id, attempt_number, status, language, metadata, started_at, created_at)
            VALUES (:id, :finding_id, 1, 'running', 'en', '{}'::jsonb, :started_at, :started_at)
        '''), {'id': uuid4(), 'finding_id': final_id, 'started_at': stale})
    assert publisher.recover_stale(None, older_than_seconds=60)['recovered'] == 1
    assert findings.get(final_id)['status'] == 'failed'
    assert publisher.status(final_id)['attempts'][0]['error'] == 'publication.interrupted'
    with engine.connect() as connection:
        audit = connection.execute(text(
            "SELECT actor_type, actor_user_id FROM platform.audit_events WHERE action = 'final_finding.publication_recovered'"
        )).one()
    assert audit[0] == 'service' and audit[1] is None
    publisher.retry_failed(job['id'], ids['user'], 'en')
    assert findings.get(final_id)['status'] == 'published'
    assert publisher.status(final_id)['attempts'][0]['attempt_number'] == 2
    engine.dispose()


def test_request_changes_marker_recovers_lost_response(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    current = findings.get(final_id)
    findings.decide(final_id, ids['user'], 'request_changes', 'Fix this', current['etag'])
    github.existing_review = {'id': 201, 'html_url': 'https://ghes.example/review/201', 'event': 'COMMENT'}
    result = publisher.request_changes(job['id'], ids['user'], 'en')
    assert result['recovered'] is True
    assert result['already_requested'] is True
    assert not any(call[0] == 'create_review' for call in github.calls)
    engine.dispose()


def test_batch_publication_rejects_unknown_job(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher = FinalFindingPublicationService(engine, FakeGitHubAdapter())
    with pytest.raises(PublicationError) as caught:
        publisher.publish_batch(str(uuid4()), str(uuid4()), 'en')
    assert caught.value.status == 404
    engine.dispose()


def test_approve_and_publish_resumes_pending_finding(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.findings SET status = 'pending' WHERE id = :id"), {'id': final_id})
    result = publisher.approve_and_publish(final_id, ids['user'], 'en')
    assert result['status'] == 'published'
    assert findings.get(final_id)['status'] == 'published'
    engine.dispose()


def test_batch_publishes_only_approved_findings(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    second_id = uuid4()
    with engine.begin() as connection:
        row = connection.execute(text('SELECT * FROM agent_runner.findings WHERE id = :id'), {'id': final_id}).mappings().one()
        values = dict(row)
        values['id'] = second_id
        values['title'] = 'Second finding'
        values['line'] = 2
        values['fingerprint'] = 'sha256:second'
        connection.execute(insert(domain.findings), values)
        connection.execute(text("UPDATE agent_runner.findings SET status = 'pending' WHERE id = :id"), {'id': final_id})
    result = publisher.publish_batch(job['id'], ids['user'], 'en')
    assert result['claimed'] == 1 and result['published'] == 1
    assert findings.get(str(second_id))['status'] == 'published'
    assert findings.get(final_id)['status'] == 'pending'
    with engine.connect() as connection:
        review_status = connection.execute(text('SELECT review_status FROM agent_runner.review_jobs WHERE id = :id'), {'id': job['id']}).scalar()
    assert review_status == 'awaiting_review'
    engine.dispose()


def test_request_changes_without_findings_is_rejected(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    with pytest.raises(PublicationError) as caught:
        publisher.request_changes(job['id'], ids['user'], 'en')
    assert caught.value.code == 'publication.no_changes_requested'
    assert not any(call[0] == 'create_review' for call in github.calls)
    engine.dispose()


def test_non_self_authored_request_changes_uses_request_changes_event(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    current = findings.get(final_id)
    findings.decide(final_id, ids['user'], 'request_changes', 'Fix this', current['etag'])
    github.author = 'someone-else'
    result = publisher.request_changes(job['id'], ids['user'], 'en')
    assert result['event'] == 'REQUEST_CHANGES'
    assert result['fallback'] is None
    engine.dispose()


def test_request_changes_missing_translation_fails_before_github(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    current = findings.get(final_id)
    findings.decide(final_id, ids['user'], 'request_changes', 'Fix this', current['etag'])
    with engine.begin() as connection:
        connection.execute(text("UPDATE agent_runner.findings SET translations = translations - 'ko' WHERE id = :id"), {'id': final_id})
    with pytest.raises(PublicationError) as caught:
        publisher.request_changes(job['id'], ids['user'], 'ko')
    assert caught.value.code == 'publication.translation_missing'
    assert github.calls == []
    engine.dispose()


def test_approved_finding_is_claimed_and_published_with_attempt(migrated_database, tmp_path) -> None:
    engine = _engine(migrated_database)
    publisher, github, findings, ids, job, final_id = _approved_finding(engine, tmp_path)
    result = publisher.publish(final_id, ids['user'], 'en')
    assert result['status'] == 'published'
    assert result['github_comment_id'] == 100
    assert result['attempt_number'] == 1
    create = next(call for call in github.calls if call[0] == 'create_inline_comment')
    assert create[3] == job['head_sha']
    assert create[4:7] == ('a.py', 1, 'RIGHT')
    assert 'a.py' not in create[7]
    marker = final_finding_publication_marker(final_id, job['head_sha'], 'en')
    assert marker in create[7]
    with engine.connect() as connection:
        attempt = connection.execute(text('SELECT status, language, github_comment_id FROM agent_runner.finding_publication_attempts')).one()
        audit = connection.execute(text("SELECT metadata::text FROM platform.audit_events WHERE action = 'final_finding.published' AND target_id = :id"), {'id': final_id}).scalar_one()
    assert attempt[0] == 'succeeded' and attempt[1] == 'en' and attempt[2] == 100
    assert 'github_comment_id' in audit
    assert 'github_comment_url' in audit
    assert 'attempt_id' in audit
    assert 'token' not in audit
    status = publisher.status(final_id)
    assert not {'title', 'body', 'translations', 'evidence', 'sources'} & status.keys()
    engine.dispose()

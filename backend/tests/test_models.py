import pytest
from pydantic import ValidationError

from app.modules.agent_runner.models import ReviewRequest


def test_standard_review_request() -> None:
    request = ReviewRequest(
        repository="openai/codex",
        pr_number=7825,
        base_branch="main",
    )

    assert request.mode == "standard"
    assert request.custom_prompt is None


def test_custom_review_requires_prompt() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            repository="openai/codex",
            pr_number=7825,
            mode="custom",
        )


def test_standard_review_rejects_custom_prompt() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            repository="openai/codex",
            pr_number=7825,
            mode="standard",
            custom_prompt="Focus on security",
        )


def test_repository_must_be_owner_repo_slug() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            repository="https://github.com/openai/codex",
            pr_number=7825,
        )


def test_head_sha_must_be_full_commit_sha() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(
            repository="openai/codex",
            pr_number=7825,
            head_sha="abc123",
        )

import pytest

from app.modules.agent_runner.publication_contracts import (
    PublicationError,
    final_finding_publication_marker,
    render_final_finding_comment,
)


FINDING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d25"
HEAD_SHA = "0123456789abcdef0123456789abcdef01234567"


def finding():
    return {
        "id": FINDING_ID,
        "severity": "p1",
        "title": "English title",
        "body": "English body",
        "suggestion": "English fix",
        "path": "src/a.py",
        "line": 4,
        "side": "right",
        "translations": {
            "zh": {"title": "中文标题", "body": "中文正文", "suggestion": "中文建议"},
            "ko": {"title": "한국어 제목", "body": "한국어 본문", "suggestion": "한국어 제안"},
        },
    }


def test_publication_marker_is_deterministic() -> None:
    marker = final_finding_publication_marker(FINDING_ID, HEAD_SHA, "zh")
    assert marker == (
        f"<!-- nexa-agent-runner:finding:{FINDING_ID}:{HEAD_SHA}:zh -->"
    )


def test_render_uses_selected_language_without_location_metadata() -> None:
    body = render_final_finding_comment(finding(), HEAD_SHA, "zh")
    assert "🟠 **P1**" in body
    assert "中文标题" in body
    assert "中文正文" in body
    assert "中文建议" in body
    assert "src/a.py" not in body
    assert final_finding_publication_marker(FINDING_ID, HEAD_SHA, "zh") in body


def test_render_requires_selected_translation() -> None:
    value = finding()
    value["translations"] = {}
    with pytest.raises(ValueError):
        render_final_finding_comment(value, HEAD_SHA, "ko")


def test_render_is_bounded_for_large_content() -> None:
    value = finding()
    value["body"] = "x" * 70_000
    body = render_final_finding_comment(value, HEAD_SHA, "en")
    assert len(body) <= 60_000
    assert final_finding_publication_marker(FINDING_ID, HEAD_SHA, "en") in body


def test_publication_error_is_sanitized_and_classified() -> None:
    error = PublicationError(429, "github.rate_limited", "Rate limited", transient=True)
    assert error.status == 429
    assert error.code == "github.rate_limited"
    assert error.transient is True
    assert "Rate limited" in str(error)

import json

import pytest
from pydantic import ValidationError

from app.modules.agent_runner.reviews import (
    FindingInput,
    StructuredReview,
    parse_structured_review,
)


def _payload() -> dict:
    return {
        "summary": "One issue found.",
        "findings": [
            {
                "severity": "P1",
                "title": "Validate token expiry",
                "path": "src/auth.py",
                "line": 42,
                "side": "RIGHT",
                "body": "Expired tokens are accepted.",
                "suggestion": "Reject expired tokens.",
            }
        ],
    }


def test_parse_structured_review_accepts_json() -> None:
    review = parse_structured_review(json.dumps(_payload()))

    assert review.summary == "One issue found."
    assert review.findings[0].severity == "P1"
    assert review.findings[0].path == "src/auth.py"


def test_parse_structured_review_accepts_markdown_fence() -> None:
    raw = f"```json\n{json.dumps(_payload())}\n```"

    review = parse_structured_review(raw)

    assert review.findings[0].line == 42


def test_parse_structured_review_rejects_invalid_json() -> None:
    with pytest.raises(ValueError, match="not valid JSON"):
        parse_structured_review("not json")


@pytest.mark.parametrize("path", ["/etc/passwd", "../secret", "src/../secret", "src\\secret"])
def test_finding_rejects_unsafe_paths(path: str) -> None:
    payload = _payload()
    payload["findings"][0]["path"] = path

    with pytest.raises(ValidationError):
        StructuredReview.model_validate(payload)


def test_finding_rejects_invalid_severity() -> None:
    payload = _payload()
    payload["findings"][0]["severity"] = "P4"

    with pytest.raises(ValidationError):
        StructuredReview.model_validate(payload)


def test_finding_defaults_to_right_side() -> None:
    payload = _payload()
    payload["findings"][0].pop("side")

    finding = FindingInput.model_validate(payload["findings"][0])

    assert finding.side == "RIGHT"

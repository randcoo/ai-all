import json
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Severity = Literal["P0", "P1", "P2", "P3"]
Side = Literal["LEFT", "RIGHT"]
ReviewLanguage = Literal["en", "zh", "ko"]
FindingStatus = Literal[
    "pending",
    "approved",
    "rejected",
    "changes_requested",
    "publishing",
    "published",
    "failed",
]


class LocalizedFinding(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    body: str = Field(..., min_length=1, max_length=10_000)
    suggestion: str = Field(..., min_length=1, max_length=10_000)


class FindingInput(BaseModel):
    severity: Severity
    issue_type: str = Field(default="other", pattern=r"^[a-z][a-z0-9_]*$", max_length=80)
    title: str = Field(..., min_length=1, max_length=200)
    path: str = Field(..., min_length=1, max_length=1024)
    line: int = Field(..., gt=0)
    side: Side = "RIGHT"
    body: str = Field(..., min_length=1, max_length=10_000)
    suggestion: str = Field(..., min_length=1, max_length=10_000)
    translations: dict[Literal["zh", "ko"], LocalizedFinding] | None = None

    @model_validator(mode="after")
    def validate_path(self):
        if self.path.startswith("/") or "\\" in self.path:
            raise ValueError("path must be a repository-relative POSIX path")
        if any(part in {"", ".", ".."} for part in self.path.split("/")):
            raise ValueError("path must not contain empty, '.' or '..' segments")
        return self


class StructuredReview(BaseModel):
    summary: str = Field(..., max_length=20_000)
    findings: list[FindingInput]


class FindingUpdate(BaseModel):
    severity: Severity | None = None
    title: str | None = Field(None, min_length=1, max_length=200)
    path: str | None = Field(None, min_length=1, max_length=1024)
    line: int | None = Field(None, gt=0)
    side: Side | None = None
    body: str | None = Field(None, min_length=1, max_length=10_000)
    suggestion: str | None = Field(None, min_length=1, max_length=10_000)
    reviewer_note: str | None = Field(None, max_length=4000)

    @model_validator(mode="after")
    def validate_update(self):
        if self.path is not None:
            if self.path.startswith("/") or "\\" in self.path:
                raise ValueError("path must be a repository-relative POSIX path")
            if any(part in {"", ".", ".."} for part in self.path.split("/")):
                raise ValueError("path must not contain empty, '.' or '..' segments")
        return self


class FindingDecision(BaseModel):
    decision: Literal["approved", "rejected", "request_changes"]
    reviewer_note: str | None = Field(None, max_length=4000)


class PublishRequest(BaseModel):
    language: ReviewLanguage = "en"


class RequestChangesRequest(BaseModel):
    language: ReviewLanguage = "en"


def parse_structured_review(raw_output: str) -> StructuredReview:
    text = raw_output.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Qoder output is not valid JSON") from exc
    return StructuredReview.model_validate(payload)

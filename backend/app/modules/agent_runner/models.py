from typing import Literal

from pydantic import BaseModel, Field, model_validator

_REPOSITORY_PATTERN = r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$"
_BRANCH_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$"
_SHA_PATTERN = r"^[0-9a-fA-F]{40}$"


class ReviewRequest(BaseModel):
    repository: str = Field(..., pattern=_REPOSITORY_PATTERN)
    pr_number: int = Field(..., gt=0)
    base_branch: str = Field("main", pattern=_BRANCH_PATTERN)
    head_sha: str | None = Field(None, pattern=_SHA_PATTERN)
    mode: Literal["standard", "custom"] = "standard"
    custom_prompt: str | None = Field(None, max_length=20_000)
    source: Literal["api", "github_webhook", "github_poll"] = "api"
    comment_enabled: bool = False

    @model_validator(mode="after")
    def validate_mode(self):
        if any(part in {".", ".."} for part in self.repository.split("/")):
            raise ValueError("repository must be an owner/repo slug")
        if self.mode == "custom" and not self.custom_prompt:
            raise ValueError("custom_prompt is required when mode is 'custom'")
        if self.mode == "standard" and self.custom_prompt:
            raise ValueError("custom_prompt is only allowed when mode is 'custom'")
        return self

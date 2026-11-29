from typing import Any, Literal

from app.modules.agent_runner.github import build_finding_comment


PublicationLanguage = Literal["en", "zh", "ko"]
_MAX_COMMENT_LENGTH = 60_000
_TRUNCATION_NOTICES = {
    "en": "_Review truncated._",
    "zh": "_Review 已截断。_",
    "ko": "_리뷰가 잘렸습니다._",
}


class PublicationError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        transient: bool = False,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.transient = transient

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": "Final Finding publication error",
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }


def final_finding_publication_marker(
    finding_id: str,
    head_sha: str,
    language: PublicationLanguage,
) -> str:
    return f"<!-- nexa-agent-runner:finding:{finding_id}:{head_sha}:{language} -->"


def render_final_finding_comment(
    finding: dict[str, Any],
    head_sha: str,
    language: PublicationLanguage = "en",
) -> str:
    if language not in {"en", "zh", "ko"}:
        raise ValueError("Unsupported publication language")
    normalized = {**finding, "severity": finding["severity"].upper()}
    legacy = build_finding_comment(normalized, language)
    legacy_marker = f"<!-- nexa-agent-runner:finding:{finding['id']} -->"
    if not legacy.endswith(legacy_marker):
        raise ValueError("Finding renderer did not produce the expected marker")
    content = legacy[: -len(legacy_marker)]
    marker = final_finding_publication_marker(finding["id"], head_sha, language)
    notice = _TRUNCATION_NOTICES[language]
    available = _MAX_COMMENT_LENGTH - len(marker)
    if len(content) > available:
        content = content[: available - len(notice)] + notice
    return content + marker

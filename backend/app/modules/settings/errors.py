from typing import Any


class SettingsError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        *,
        title: str | None = None,
        errors: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.title = title or {
            400: "Invalid Settings request",
            403: "Settings access forbidden",
            404: "Settings resource not found",
            409: "Settings version conflict",
            428: "Settings precondition required",
            503: "Settings storage unavailable",
        }.get(status, "Settings error")
        self.errors = errors or []

    def problem(self) -> dict[str, Any]:
        problem: dict[str, Any] = {
            "type": f"urn:nexa:problem:{self.code}",
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }
        if self.errors:
            problem["errors"] = self.errors
        return problem

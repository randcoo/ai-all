from typing import Any


class AuditError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.title = {
            400: "Invalid Audit request",
            401: "Audit authentication required",
            403: "Audit access forbidden",
            404: "Audit resource not found",
            409: "Audit resource conflict",
            503: "Audit storage unavailable",
        }.get(status, "Audit error")

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": self.title,
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }

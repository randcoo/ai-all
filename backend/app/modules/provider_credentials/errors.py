from typing import Any


class CredentialError(Exception):
    def __init__(self, status: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail

    def problem(self) -> dict[str, Any]:
        return {
            "type": f"urn:nexa:problem:{self.code}",
            "title": "Provider Credential error",
            "status": self.status,
            "code": self.code,
            "detail": self.detail,
        }

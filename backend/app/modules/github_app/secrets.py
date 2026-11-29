import os
from pathlib import Path

from app.modules.github_app.errors import GitHubAppError


class EnvironmentSecretResolver:
    def resolve(self, reference: str) -> bytes:
        if reference.startswith("env://"):
            name = reference.removeprefix("env://")
            value = os.environ.get(name)
            if value is None:
                raise GitHubAppError(
                    503,
                    "github_app.secret_unavailable",
                    "Configured environment Secret is unavailable",
                )
            return value.encode("utf-8")
        if reference.startswith("file://"):
            path = Path(reference.removeprefix("file://"))
            try:
                if not path.is_absolute() or not path.is_file():
                    raise OSError("Secret file is unavailable")
                data = path.read_bytes()
            except OSError as exc:
                raise GitHubAppError(
                    503,
                    "github_app.secret_unavailable",
                    "Configured Secret file is unavailable",
                ) from exc
            if not data or len(data) > 1_000_000:
                raise GitHubAppError(
                    503,
                    "github_app.secret_unavailable",
                    "Configured Secret file is invalid",
                )
            return data
        raise GitHubAppError(
            503,
            "github_app.secret_resolver_unavailable",
            "No resolver is configured for this Secret reference",
        )

import re

from app.modules.github_app.errors import GitHubAppError


_HOST = re.compile(r"^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*(?::[0-9]{1,5})?$")


def validate_host(host: str) -> str:
    if not isinstance(host, str):
        raise GitHubAppError(400, "github_app.host_invalid", "GHES host is invalid")
    normalized = host.strip().lower().rstrip('.')
    if normalized in {"github.com", "www.github.com", "api.github.com"}:
        raise GitHubAppError(400, "github_app.public_host_forbidden", "Public github.com is not a GHES target")
    if not _HOST.fullmatch(normalized):
        raise GitHubAppError(400, "github_app.host_invalid", "GHES host must be a hostname with optional port")
    return normalized


def validate_secret_ref(reference: str) -> str:
    if not isinstance(reference, str) or not reference.startswith(('k8s://', 'secret://', 'env://', 'file://')):
        raise GitHubAppError(400, "github_app.secret_ref_invalid", "A deployment Secret reference is required")
    if reference.startswith(('env://', 'file://')) and not reference.split('://', 1)[1]:
        raise GitHubAppError(400, "github_app.secret_ref_invalid", "Secret reference target is required")
    if '-----BEGIN' in reference or re.search(r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]', reference):
        raise GitHubAppError(400, "github_app.secret_ref_invalid", "Raw Secret material is not accepted")
    return reference

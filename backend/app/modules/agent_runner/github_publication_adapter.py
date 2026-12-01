from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.db import schema as domain
from app.modules.agent_runner.publication_contracts import PublicationError
from app.modules.github_app.errors import GitHubAppError
from app.modules.github_app.validation import validate_host


_SHA = re.compile(r"^[0-9a-f]{40}$")
_MAX_RESPONSE_BYTES = 2_000_000


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class UrllibGitHubClient:
    def request(
        self,
        method: str,
        url: str,
        *,
        token: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[int, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        request = Request(
            url,
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "nexa-final-finding-publisher",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            with build_opener(_NoRedirect).open(request, timeout=30) as response:
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
                status = response.status
        except HTTPError as exc:
            return exc.code, {}
        except URLError as exc:
            raise PublicationError(
                502,
                "github.transport_failed",
                "GitHub transport failed",
                transient=True,
            ) from exc
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise PublicationError(502, "github.response_too_large", "GitHub response was too large")
        if not raw:
            return status, {}
        try:
            return status, json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid JSON") from exc


@dataclass(frozen=True)
class _Target:
    host: str
    repository: str
    token: str = field(repr=False)


class GhesPublicationAdapter:
    def __init__(
        self,
        engine: Engine,
        app_service: Any,
        secret_resolver: Any,
        http_client: Any,
    ) -> None:
        self.engine = engine
        self.app_service = app_service
        self.secret_resolver = secret_resolver
        self.http_client = http_client

    def _target(self, repository_id: str) -> _Target:
        try:
            with self.engine.connect() as connection:
                row = connection.execute(
                    select(
                        domain.repositories.c.workspace_id,
                        domain.repositories.c.enterprise_instance_id,
                        domain.repositories.c.full_name,
                        domain.repositories.c.access_mode,
                        domain.repositories.c.installation_id,
                        domain.repositories.c.service_account_connection_id,
                        domain.github_enterprise_instances.c.host,
                    )
                    .select_from(domain.repositories)
                    .join(
                        domain.github_enterprise_instances,
                        domain.github_enterprise_instances.c.id == domain.repositories.c.enterprise_instance_id,
                    )
                    .where(
                        domain.repositories.c.id == repository_id,
                        domain.repositories.c.enabled.is_(True),
                        domain.repositories.c.deleted_at.is_(None),
                    )
                ).mappings().first()
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc
        if row is None:
            raise PublicationError(404, "publication.repository_not_found", "Repository not found")
        try:
            host = validate_host(row["host"])
        except GitHubAppError as exc:
            raise PublicationError(exc.status, exc.code, exc.detail) from exc
        if row["access_mode"] == "github_app":
            binding = self._active_binding(row["workspace_id"], row["installation_id"])
            if binding is None:
                raise PublicationError(409, "publication.binding_inactive", "Workspace Installation binding is not active")
            try:
                with self.engine.connect() as connection:
                    installation_enterprise_id = connection.execute(
                        select(domain.github_installations.c.enterprise_instance_id).where(
                            domain.github_installations.c.id == row["installation_id"],
                        )
                    ).scalar_one()
            except SQLAlchemyError as exc:
                raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc
            if str(installation_enterprise_id) != str(row["enterprise_instance_id"]):
                raise PublicationError(409, "publication.binding_enterprise_mismatch", "Repository and Installation belong to different GHES instances")
            try:
                token = self.app_service.issue_token(row["installation_id"])["token"]
            except GitHubAppError as exc:
                raise PublicationError(
                    exc.status,
                    exc.code,
                    "GitHub Installation token is unavailable",
                    transient=exc.status == 429 or exc.status >= 500,
                ) from exc
        elif row["access_mode"] == "service_account_pat":
            account = self._active_service_account(
                row["workspace_id"],
                row["enterprise_instance_id"],
                row["service_account_connection_id"],
            )
            if account is None:
                raise PublicationError(409, "publication.service_account_inactive", "Service Account is not active")
            try:
                token = self.secret_resolver.resolve(account["token_secret_ref"])
            except GitHubAppError as exc:
                raise PublicationError(exc.status, exc.code, "Service Account Secret is unavailable") from exc
            if isinstance(token, bytes):
                token = token.decode("utf-8")
        else:
            raise PublicationError(403, "publication.read_only", "Repository access mode cannot publish")
        if not isinstance(token, str) or not token:
            raise PublicationError(503, "publication.token_unavailable", "GitHub token is unavailable")
        return _Target(host=host, repository=row["full_name"], token=token)

    def _active_binding(self, workspace_id, installation_id) -> bool:
        try:
            with self.engine.connect() as connection:
                return connection.execute(
                    select(domain.workspace_github_installations.c.workspace_id).where(
                        domain.workspace_github_installations.c.workspace_id == workspace_id,
                        domain.workspace_github_installations.c.installation_id == installation_id,
                        domain.workspace_github_installations.c.is_primary.is_(True),
                        domain.workspace_github_installations.c.status == "active",
                    )
                ).first() is not None
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc

    def _active_service_account(self, workspace_id, enterprise_id, connection_id):
        try:
            with self.engine.connect() as connection:
                return connection.execute(
                    select(domain.github_service_account_connections.c.token_secret_ref).where(
                        domain.github_service_account_connections.c.id == connection_id,
                        domain.github_service_account_connections.c.workspace_id == workspace_id,
                        domain.github_service_account_connections.c.enterprise_instance_id == enterprise_id,
                        domain.github_service_account_connections.c.access_mode == "service_account_pat",
                        domain.github_service_account_connections.c.status == "active",
                    )
                ).mappings().first()
        except SQLAlchemyError as exc:
            raise PublicationError(503, "publication.storage_unavailable", "Publication storage is unavailable") from exc

    def _request(
        self,
        target: _Target,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        url = f"https://{target.host}/api/v3/{path.lstrip('/')}"
        try:
            status, data = self.http_client.request(
                method,
                url,
                token=target.token,
                payload=payload,
            )
        except PublicationError:
            raise
        except Exception as exc:
            raise PublicationError(
                502,
                "github.transport_failed",
                "GitHub transport failed",
                transient=True,
            ) from exc
        if status >= 400:
            if status in {401, 403}:
                raise PublicationError(403, "github.auth_failed", "GitHub authentication failed")
            if status == 404:
                raise PublicationError(404, "github.not_found", "GitHub resource was not found")
            if status in {409, 422}:
                raise PublicationError(409, "github.rejected", "GitHub rejected the publication request")
            if status == 429:
                raise PublicationError(429, "github.rate_limited", "GitHub rate limit reached", transient=True)
            raise PublicationError(502, "github.upstream_failure", "GitHub upstream failure", transient=True)
        return data

    @staticmethod
    def _repository_path(target: _Target) -> str:
        return f"repos/{quote(target.repository, safe='/')}"

    def get_pull_request(self, repository_id: str, pr_number: int) -> dict[str, Any]:
        target = self._target(repository_id)
        data = self._request(target, "GET", f"{self._repository_path(target)}/pulls/{pr_number}")
        try:
            head_sha = data["head"]["sha"]
            author = data["user"]["login"]
        except (KeyError, TypeError) as exc:
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid PR data") from exc
        if not isinstance(head_sha, str) or not _SHA.fullmatch(head_sha) or not isinstance(author, str):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid PR data")
        return {"head_sha": head_sha, "author": author}

    def get_authenticated_user(self, repository_id: str) -> str:
        target = self._target(repository_id)
        data = self._request(target, "GET", "user")
        try:
            login = data["login"]
        except (KeyError, TypeError) as exc:
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid user data") from exc
        if not isinstance(login, str) or not login:
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid user data")
        return login

    @staticmethod
    def _contains_exact_marker(body: Any, marker: str) -> bool:
        return isinstance(body, str) and any(
            line.strip() == marker for line in body.splitlines()
        )

    def find_comment_by_marker(self, repository_id: str, pr_number: int, marker: str) -> dict[str, Any] | None:
        target = self._target(repository_id)
        page = 1
        seen: set[Any] = set()
        while True:
            data = self._request(
                target,
                "GET",
                f"{self._repository_path(target)}/pulls/{pr_number}/comments?per_page=100&page={page}",
            )
            if not isinstance(data, list):
                raise PublicationError(502, "github.invalid_response", "GitHub returned invalid comment data")
            identifiers = [item.get("id") for item in data if isinstance(item, dict) and item.get("id")]
            if not data or (identifiers and all(identifier in seen for identifier in identifiers)):
                break
            seen.update(identifiers)
            for comment in data:
                if isinstance(comment, dict) and self._contains_exact_marker(comment.get("body"), marker):
                    if not comment.get("id") or not comment.get("html_url"):
                        raise PublicationError(502, "github.invalid_response", "GitHub returned invalid comment data")
                    return {"id": comment["id"], "html_url": comment["html_url"]}
            if len(data) < 100:
                break
            page += 1
        return None

    def find_review_by_marker(self, repository_id: str, pr_number: int, marker: str) -> dict[str, Any] | None:
        target = self._target(repository_id)
        page = 1
        seen: set[Any] = set()
        while True:
            data = self._request(
                target,
                "GET",
                f"{self._repository_path(target)}/pulls/{pr_number}/reviews?per_page=100&page={page}",
            )
            if not isinstance(data, list):
                raise PublicationError(502, "github.invalid_response", "GitHub returned invalid Review data")
            identifiers = [item.get("id") for item in data if isinstance(item, dict) and item.get("id")]
            if not data or (identifiers and all(identifier in seen for identifier in identifiers)):
                break
            seen.update(identifiers)
            for review in data:
                if not isinstance(review, dict) or not self._contains_exact_marker(review.get("body"), marker):
                    continue
                if not review.get("id") or not review.get("html_url"):
                    raise PublicationError(502, "github.invalid_response", "GitHub returned invalid Review data")
                return {
                    "id": review["id"],
                    "html_url": review["html_url"],
                    "event": review.get("event"),
                }
            if len(data) < 100:
                break
            page += 1
        return None

    def create_inline_comment(
        self,
        repository_id: str,
        pr_number: int,
        commit_id: str,
        path: str,
        line: int,
        side: str,
        body: str,
    ) -> dict[str, Any]:
        target = self._target(repository_id)
        data = self._request(
            target,
            "POST",
            f"{self._repository_path(target)}/pulls/{pr_number}/comments",
            {
                "body": body,
                "commit_id": commit_id,
                "path": path,
                "line": line,
                "side": side,
            },
        )
        return self._publication_result(data, "comment")

    def create_review(
        self,
        repository_id: str,
        pr_number: int,
        commit_id: str,
        body: str,
        event: str,
    ) -> dict[str, Any]:
        if event not in {"REQUEST_CHANGES", "COMMENT"}:
            raise PublicationError(400, "publication.event_invalid", "Review event is invalid")
        target = self._target(repository_id)
        data = self._request(
            target,
            "POST",
            f"{self._repository_path(target)}/pulls/{pr_number}/reviews",
            {"body": body, "commit_id": commit_id, "event": event},
        )
        return self._publication_result(data, "review")

    def create_branch(self, repository_id: str, branch_name: str, source_sha: str) -> None:
        if not branch_name.startswith("nexa/remediation/") or not _SHA.fullmatch(source_sha):
            raise PublicationError(400, "remediation.target_invalid", "Remediation branch or source commit is invalid")
        target = self._target(repository_id)
        self._request(
            target, "POST", f"{self._repository_path(target)}/git/refs",
            {"ref": f"refs/heads/{branch_name}", "sha": source_sha},
        )

    def create_remediation_commit(
        self, repository_id: str, branch_name: str, parent_sha: str,
        files: dict[str, str], message: str,
    ) -> str:
        if not branch_name.startswith("nexa/remediation/") or not _SHA.fullmatch(parent_sha) or not files:
            raise PublicationError(400, "remediation.target_invalid", "Remediation commit input is invalid")
        target = self._target(repository_id)
        base = f"{self._repository_path(target)}/git"
        tree = []
        for path, content in files.items():
            blob = self._request(target, "POST", f"{base}/blobs", {"content": content, "encoding": "utf-8"})
            if not isinstance(blob, dict) or not blob.get("sha"):
                raise PublicationError(502, "github.invalid_response", "GitHub returned invalid blob data")
            tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        created_tree = self._request(target, "POST", f"{base}/trees", {"base_tree": parent_sha, "tree": tree})
        if not isinstance(created_tree, dict) or not created_tree.get("sha"):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid tree data")
        commit = self._request(target, "POST", f"{base}/commits", {
            "message": message, "tree": created_tree["sha"], "parents": [parent_sha],
        })
        if not isinstance(commit, dict) or not _SHA.fullmatch(str(commit.get("sha", ""))):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid commit data")
        self._request(target, "PATCH", f"{base}/refs/heads/{quote(branch_name, safe='/')}", {"sha": commit["sha"], "force": False})
        return commit["sha"]

    def create_remediation_pull_request(
        self, repository_id: str, base_branch: str, branch_name: str,
        title: str, body: str,
    ) -> dict[str, Any]:
        if not branch_name.startswith("nexa/remediation/") or not body.startswith("<!-- nexa:remediation -->"):
            raise PublicationError(400, "remediation.marker_required", "A Nexa remediation PR marker is required")
        target = self._target(repository_id)
        data = self._request(target, "POST", f"{self._repository_path(target)}/pulls", {
            "title": title, "body": body, "base": base_branch, "head": branch_name,
        })
        if not isinstance(data, dict) or not isinstance(data.get("number"), int) or not data.get("html_url"):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid pull request data")
        return {"number": data["number"], "html_url": data["html_url"]}

    def get_remediation_pull_request(self, repository_id: str, pr_number: int) -> dict[str, Any]:
        target = self._target(repository_id)
        data = self._request(target, "GET", f"{self._repository_path(target)}/pulls/{pr_number}")
        if not isinstance(data, dict) or not isinstance(data.get("state"), str):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid pull request data")
        body = data.get("body")
        if not isinstance(body, str) or not self._contains_exact_marker(body, "<!-- nexa:remediation -->"):
            raise PublicationError(409, "remediation.pr_not_automation_created", "Pull request lacks the Nexa remediation marker")
        return {
            "state": data["state"], "merged": data.get("merged") is True,
            "head_sha": data.get("head", {}).get("sha"), "body": body,
        }

    def get_required_checks(self, repository_id: str, head_sha: str, names: list[str]) -> dict[str, str]:
        if not names or not _SHA.fullmatch(head_sha):
            raise PublicationError(400, "remediation.checks_required", "At least one required check and a valid Head SHA are required")
        target = self._target(repository_id)
        data = self._request(
            target, "GET",
            f"{self._repository_path(target)}/commits/{head_sha}/check-runs?per_page=100&filter=latest",
        )
        if not isinstance(data, dict) or not isinstance(data.get("check_runs"), list):
            raise PublicationError(502, "github.invalid_response", "GitHub returned invalid check data")
        statuses = {run.get("name"): run.get("conclusion") or run.get("status") for run in data["check_runs"] if isinstance(run, dict)}
        return {name: statuses.get(name, "missing") for name in names}

    def merge_remediation_pull_request(self, repository_id: str, pr_number: int, head_sha: str) -> bool:
        target = self._target(repository_id)
        data = self._request(target, "PUT", f"{self._repository_path(target)}/pulls/{pr_number}/merge", {
            "merge_method": "squash", "sha": head_sha,
        })
        return isinstance(data, dict) and data.get("merged") is True

    @staticmethod
    def _publication_result(data: Any, kind: str) -> dict[str, Any]:
        if not isinstance(data, dict) or not data.get("id") or not data.get("html_url"):
            raise PublicationError(502, "github.invalid_response", f"GitHub returned invalid {kind} data")
        return {"id": data["id"], "html_url": data["html_url"]}

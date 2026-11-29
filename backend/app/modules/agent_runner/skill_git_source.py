import ipaddress
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import tempfile
from typing import Any, Callable
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from app.modules.agent_runner.skill_errors import SkillBundleError


_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_HOST_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def validate_git_source(uri: str, source_ref: str) -> tuple[str, str]:
    if not isinstance(uri, str) or not uri or any(character.isspace() or ord(character) < 32 for character in uri):
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source URI is invalid")
    if unquote(uri) != uri or "?" in uri or "#" in uri or "\\" in uri:
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source URI contains encoded or unsupported components")
    if not _COMMIT.fullmatch(source_ref):
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source_ref must be a full lowercase commit SHA")
    try:
        parsed = urlsplit(uri)
        port = parsed.port
    except ValueError as exc:
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source URI is invalid") from exc
    host = parsed.hostname
    if parsed.scheme not in {"https", "ssh"} or not host or parsed.username or parsed.password:
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Only credential-free HTTPS and SSH Git URIs are allowed")
    if not parsed.path or parsed.path.startswith("//") or host.startswith(("-", ".")):
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source URI contains unsupported components")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        labels = host.rstrip(".").split(".")
        if len(host) > 253 or len(labels) < 2 or any(not _HOST_LABEL.fullmatch(label) for label in labels):
            raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source hostname is invalid")
    if port is not None and not 1 <= port <= 65535:
        raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source port is invalid")
    return uri, source_ref


def _default_runner(argv: list[str], *, env: dict[str, str], timeout: int, **_: Any) -> subprocess.CompletedProcess[str]:
    process = subprocess.Popen(
        argv,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise exc
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


class GitSourceInstaller:
    def __init__(
        self,
        root: Path,
        *,
        runner: Callable[..., subprocess.CompletedProcess[str]] = _default_runner,
        resolver: Callable[[str, int], list[tuple]] = socket.getaddrinfo,
        timeout_seconds: int = 60,
    ) -> None:
        self.root = root.resolve()
        self.runner = runner
        self.resolver = resolver
        self.timeout_seconds = timeout_seconds
        self.allowed_hosts = {
            host.strip().lower()
            for host in os.environ.get("NEXA_SKILL_GIT_ALLOWED_HOSTS", "").split(",")
            if host.strip()
        }

    def _validate_destination(self, uri: str) -> None:
        parsed = urlsplit(uri)
        host = parsed.hostname.lower()
        if host in self.allowed_hosts:
            return
        try:
            addresses = self.resolver(host, parsed.port or (443 if parsed.scheme == "https" else 22))
        except OSError as exc:
            raise SkillBundleError(503, "skill_bundle.git_unavailable", "Git source host could not be resolved") from exc
        if not addresses:
            raise SkillBundleError(503, "skill_bundle.git_unavailable", "Git source host could not be resolved")
        for address in addresses:
            try:
                resolved = ipaddress.ip_address(address[4][0])
            except ValueError as exc:
                raise SkillBundleError(400, "skill_bundle.git_source_invalid", "Git source resolved to an invalid address") from exc
            if not resolved.is_global:
                raise SkillBundleError(400, "skill_bundle.git_source_forbidden", "Git source resolves to a non-public address; configure NEXA_SKILL_GIT_ALLOWED_HOSTS explicitly")

    def _run(self, argv: list[str], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return self.runner(
            argv,
            env=env,
            timeout=self.timeout_seconds,
            capture_output=True,
            text=True,
            check=False,
        )

    def install(
        self,
        uri: str,
        source_ref: str,
        *,
        validator: Callable[[Path], Any] | None = None,
    ) -> Path:
        uri, source_ref = validate_git_source(uri, source_ref)
        self._validate_destination(uri)
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".git-install-", dir=self.root))
        repository = temporary / "repo"
        final = self.root / f"git-{uuid4().hex}"
        activated = False
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(temporary),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_SSH_COMMAND": "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o IdentityAgent=none",
        }
        common = [
            "-c", "core.hooksPath=/dev/null",
            "-c", "credential.helper=",
            "-c", "protocol.file.allow=never",
            "-c", "protocol.ext.allow=never",
            "-c", "http.followRedirects=false",
        ]
        try:
            cloned = self._run([
                "git", *common, "clone", "--quiet", "--no-checkout", "--", uri, str(repository),
            ], env)
            if cloned.returncode != 0:
                raise SkillBundleError(502, "skill_bundle.git_clone_failed", "Git source could not be cloned")
            checked_out = self._run([
                "git", "-C", str(repository), "-c", "core.hooksPath=/dev/null",
                "checkout", "--quiet", "--detach", source_ref, "--",
            ], env)
            if checked_out.returncode != 0:
                raise SkillBundleError(502, "skill_bundle.git_checkout_failed", "Git source commit could not be checked out")
            head = self._run(["git", "-C", str(repository), "rev-parse", "HEAD"], env)
            if head.returncode != 0 or head.stdout.strip() != source_ref:
                raise SkillBundleError(409, "skill_bundle.git_head_mismatch", "Git source Head does not match the requested commit")
            if validator:
                validator(repository)
            repository.rename(final)
            activated = True
            return final
        except subprocess.TimeoutExpired as exc:
            raise SkillBundleError(504, "skill_bundle.git_timeout", "Git source installation timed out") from exc
        except FileNotFoundError as exc:
            raise SkillBundleError(503, "skill_bundle.git_unavailable", "Git executable is unavailable") from exc
        except OSError as exc:
            raise SkillBundleError(503, "skill_bundle.git_unavailable", "Git source storage is unavailable") from exc
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
            if final.exists() and not activated and not final.is_symlink():
                shutil.rmtree(final, ignore_errors=True)

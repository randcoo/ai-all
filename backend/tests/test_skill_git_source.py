from pathlib import Path
import socket
import subprocess
from types import SimpleNamespace

import pytest

from app.modules.agent_runner.skill_git_source import GitSourceInstaller, validate_git_source
from app.modules.agent_runner.skill_bundles import SkillBundleError


SHA = "a" * 40


def public_resolver(host, port):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


@pytest.mark.parametrize("uri", [
    "https://github.com/example/skills.git",
    "ssh://git.example.com/team/skills.git",
])
def test_accepts_credential_free_https_and_ssh(uri: str) -> None:
    assert validate_git_source(uri, SHA) == (uri, SHA)


@pytest.mark.parametrize("uri", [
    "file:///tmp/skills",
    "http://github.com/example/skills.git",
    "https://user:token@github.com/example/skills.git",
    "https://github.com/example/skills.git?token=secret",
    "https://github.com/example/skills.git#main",
    "https://github.com/example/skills.git?",
    "https://github.com/example/skills.git#",
    "ssh://user%40git.example.com/team/skills.git",
    "https://-option.example.com/skills.git",
    "--upload-pack=evil",
])
def test_rejects_unsafe_git_uris_before_execution(uri: str) -> None:
    with pytest.raises(SkillBundleError) as caught:
        validate_git_source(uri, SHA)
    assert caught.value.code == "skill_bundle.git_source_invalid"


@pytest.mark.parametrize("ref", ["main", "v1", "../x", "-x", "A" * 40, "a" * 39])
def test_requires_an_exact_lowercase_commit_ref(ref: str) -> None:
    with pytest.raises(SkillBundleError) as caught:
        validate_git_source("https://github.com/example/skills.git", ref)
    assert caught.value.code == "skill_bundle.git_source_invalid"


def test_installer_uses_fixed_argv_and_atomically_activates(tmp_path: Path) -> None:
    calls = []

    def runner(argv, **kwargs):
        calls.append((argv, kwargs))
        if "clone" in argv:
            Path(argv[-1]).mkdir(parents=True)
        if "rev-parse" in argv:
            return SimpleNamespace(returncode=0, stdout=SHA + "\n")
        return SimpleNamespace(returncode=0, stdout="")

    installer = GitSourceInstaller(tmp_path, runner=runner, resolver=public_resolver)
    validated = []
    installed = installer.install(
        "https://github.com/example/skills.git",
        SHA,
        validator=lambda path: validated.append(path),
    )

    assert installed.is_dir()
    assert validated[0].name == "repo"
    assert not validated[0].exists()
    assert installed.is_relative_to(tmp_path)
    assert not list(tmp_path.glob(".git-install-*"))
    clone = calls[0][0]
    assert "core.hooksPath=/dev/null" in clone
    assert "credential.helper=" in clone
    assert "protocol.file.allow=never" in clone
    assert "protocol.ext.allow=never" in clone
    assert "--no-checkout" in clone
    assert calls[0][1]["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert "BatchMode=yes" in calls[0][1]["env"]["GIT_SSH_COMMAND"]
    assert calls[0][1]["timeout"] == 60


def test_private_destinations_require_an_explicit_allowlist(tmp_path: Path) -> None:
    called = []

    def runner(argv, **kwargs):
        called.append(argv)
        return SimpleNamespace(returncode=0, stdout="")

    def private_resolver(host, port):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", port))]

    installer = GitSourceInstaller(tmp_path, runner=runner, resolver=private_resolver)
    with pytest.raises(SkillBundleError) as caught:
        installer.install("https://git.internal.example.com/skills.git", SHA)

    assert caught.value.code == "skill_bundle.git_source_forbidden"
    assert called == []


def test_installer_cleans_up_on_head_mismatch(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        if "clone" in argv:
            Path(argv[-1]).mkdir(parents=True)
        if "rev-parse" in argv:
            return SimpleNamespace(returncode=0, stdout="b" * 40 + "\n")
        return SimpleNamespace(returncode=0, stdout="")

    installer = GitSourceInstaller(tmp_path, runner=runner, resolver=public_resolver)
    with pytest.raises(SkillBundleError) as caught:
        installer.install("https://github.com/example/skills.git", SHA)

    assert caught.value.code == "skill_bundle.git_head_mismatch"
    assert list(tmp_path.iterdir()) == []


def test_installer_cleans_up_on_timeout(tmp_path: Path) -> None:
    def runner(argv, **kwargs):
        if "clone" in argv:
            Path(argv[-1]).mkdir(parents=True)
        raise subprocess.TimeoutExpired(argv, 60)

    installer = GitSourceInstaller(tmp_path, runner=runner, resolver=public_resolver)
    with pytest.raises(SkillBundleError) as caught:
        installer.install("https://github.com/example/skills.git", SHA)

    assert caught.value.code == "skill_bundle.git_timeout"
    assert list(tmp_path.iterdir()) == []

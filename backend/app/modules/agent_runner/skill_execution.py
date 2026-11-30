import hashlib
import os
from pathlib import Path
import stat
from typing import Any

from app.modules.agent_runner.skill_bundles import SkillBundleError, canonical_checksum, validate_manifest


MAX_SKILL_ENTRY_BYTES = 64 * 1024
MAX_SKILL_ENTRIES_BYTES = 1024 * 1024


def _source_checksum(row: dict[str, Any]) -> str:
    source_ref = row["source_ref"]
    if row["source_type"] == "git":
        if not isinstance(source_ref, str) or ":sha256:" not in source_ref:
            raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source reference is invalid")
        return "sha256:" + source_ref.rsplit(":sha256:", 1)[1]
    if row["source_type"] != "local" or not isinstance(source_ref, str):
        raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source reference is invalid")
    return source_ref


def _open_source(root: Path, source: Path) -> int:
    root = Path(os.path.abspath(root))
    source = Path(os.path.abspath(source))
    try:
        parts = source.relative_to(root).parts
    except ValueError as exc:
        raise SkillBundleError(400, "skill_bundle.source_outside_root", "Source must be inside the configured root") from exc
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    root_fd = os.open(root, directory_flags)
    current = root_fd
    try:
        for part in parts:
            if part in {"", ".", ".."}:
                raise SkillBundleError(400, "skill_bundle.source_outside_root", "Source path is unsafe")
            child = os.open(part, directory_flags, dir_fd=current)
            if current != root_fd:
                os.close(current)
            current = child
        if current != root_fd:
            os.close(root_fd)
        return current
    except Exception:
        if current != root_fd:
            os.close(current)
        os.close(root_fd)
        raise


def _source_files(source_fd: int, exclude_git_metadata: bool) -> list[tuple[str, ...]]:
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    files: list[tuple[str, ...]] = []

    def walk(descriptor: int, prefix: tuple[str, ...]) -> None:
        with os.scandir(descriptor) as iterator:
            entries = sorted(iterator, key=lambda entry: entry.name)
        for entry in entries:
            relative = (*prefix, entry.name)
            if entry.is_symlink():
                raise SkillBundleError(400, "skill_bundle.symlink_forbidden", "Skill Bundle sources cannot contain symlinks")
            if entry.is_dir(follow_symlinks=False):
                if exclude_git_metadata and not prefix and entry.name == ".git":
                    continue
                child = os.open(entry.name, directory_flags, dir_fd=descriptor)
                try:
                    walk(child, relative)
                finally:
                    os.close(child)
            elif entry.is_file(follow_symlinks=False):
                files.append(relative)
            else:
                raise SkillBundleError(400, "skill_bundle.source_invalid", "Skill Bundle sources must contain regular files")

    walk(source_fd, ())
    return sorted(files, key=lambda parts: "/".join(parts))


def _open_source_file(source_fd: int, parts: tuple[str, ...]) -> int:
    directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    current = os.dup(source_fd)
    try:
        for part in parts[:-1]:
            child = os.open(part, directory_flags, dir_fd=current)
            os.close(current)
            current = child
        descriptor = os.open(parts[-1], os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0), dir_fd=current)
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise SkillBundleError(400, "skill_bundle.source_invalid", "Skill source entry is not a regular file")
        return descriptor
    finally:
        os.close(current)


def capture_skill_snapshot(row: dict[str, Any], provider_code: str, root: Path) -> dict[str, Any]:
    manifest = validate_manifest(
        row["manifest"], expected_key=row["manifest"]["key"], expected_version=row["version"],
        expected_status="published",
    )
    adaptation = manifest["provider_adaptations"].get(provider_code)
    if adaptation is None or provider_code not in manifest["compatibility"]["providers"]:
        raise SkillBundleError(400, "skill_bundle.provider_unsupported", "Provider is not supported by this Skill Bundle")
    expected_checksum = _source_checksum(row)
    declared = {skill["entry"]: skill for skill in manifest["skills"]}
    names = set()
    for skill in manifest["skills"]:
        if len(skill["name"]) > 64 or skill["name"] in names:
            raise SkillBundleError(400, "skill_bundle.skills_invalid", "Skill names must be unique and at most 64 characters")
        names.add(skill["name"])

    try:
        source_fd = _open_source(root, Path(row["source_uri"]))
    except SkillBundleError:
        raise
    except OSError as exc:
        raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source changed or is unavailable") from exc
    try:
        try:
            files = _source_files(source_fd, row["source_type"] == "git")
        except SkillBundleError:
            raise
        except OSError as exc:
            raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source changed while it was inspected") from exc
        file_paths = {"/".join(parts): parts for parts in files}
        missing = set(declared) - set(file_paths)
        if missing:
            raise SkillBundleError(400, "skill_bundle.entry_missing", "Skill entry is missing or unsafe")
        digest = hashlib.sha256()
        captured: dict[str, bytes] = {}
        total_bytes = 0
        for relative, parts in sorted(file_paths.items()):
            try:
                descriptor = _open_source_file(source_fd, parts)
            except SkillBundleError:
                raise
            except OSError as exc:
                raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source changed while it was read") from exc
            try:
                digest.update(relative.encode())
                digest.update(b"\0")
                content = bytearray() if relative in declared else None
                while chunk := os.read(descriptor, 1024 * 1024):
                    digest.update(chunk)
                    if content is not None:
                        content.extend(chunk)
                        if len(content) > MAX_SKILL_ENTRY_BYTES:
                            raise SkillBundleError(400, "skill_bundle.entry_too_large", "Skill entry exceeds 64 KiB")
                digest.update(b"\0")
                if content is not None:
                    total_bytes += len(content)
                    if total_bytes > MAX_SKILL_ENTRIES_BYTES:
                        raise SkillBundleError(400, "skill_bundle.entry_too_large", "Skill entries exceed 1 MiB in total")
                    captured[relative] = bytes(content)
            finally:
                os.close(descriptor)
    finally:
        os.close(source_fd)

    checksum = "sha256:" + digest.hexdigest()
    if checksum != expected_checksum:
        raise SkillBundleError(409, "skill_bundle.source_changed", "Skill source changed after publication")
    entries = []
    for skill in manifest["skills"]:
        data = captured[skill["entry"]]
        if b"\0" in data:
            raise SkillBundleError(400, "skill_bundle.entry_not_text", "Skill entry must be UTF-8 text without NUL")
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SkillBundleError(400, "skill_bundle.entry_not_text", "Skill entry must be UTF-8 text") from exc
        entries.append({
            "name": skill["name"], "entry": skill["entry"], "invocation": skill["invocation"],
            "content": content,
            "content_checksum": "sha256:" + hashlib.sha256(data).hexdigest(),
        })
    return {
        "skill_version_id": str(row["id"]), "key": manifest["key"], "version": row["version"],
        "checksum": row["checksum"], "source_ref": row["source_ref"], "manifest": manifest,
        "selected_provider_adaptation": adaptation, "skill_entries": entries,
    }


def materialize_skill_snapshot(snapshot: dict[str, Any], provider_home: Path, provider_code: str) -> list[str]:
    from app.modules.agent_runner.provider_execution import ProviderExecutionError

    def invalid(detail: str) -> ProviderExecutionError:
        return ProviderExecutionError(400, "execution.skill_snapshot_invalid", detail)

    if not isinstance(snapshot, dict) or "skill_entries" not in snapshot:
        raise ProviderExecutionError(400, "execution.skill_snapshot_incomplete", "Skill snapshot has no captured entries")
    try:
        manifest = validate_manifest(
            snapshot["manifest"], expected_key=snapshot["key"], expected_version=snapshot["version"],
            expected_status="published",
        )
        if canonical_checksum(manifest) != snapshot["checksum"]:
            raise invalid("Skill manifest checksum does not match")
        if snapshot["selected_provider_adaptation"] != manifest["provider_adaptations"].get(provider_code):
            raise invalid("Skill Provider adaptation does not match")
        if provider_code not in manifest["compatibility"]["providers"]:
            raise invalid("Skill does not support this Provider")
        if not isinstance(snapshot["source_ref"], str) or not snapshot["source_ref"]:
            raise invalid("Skill source reference is missing")
        entries = snapshot["skill_entries"]
        if not isinstance(entries, list) or len(entries) != len(manifest["skills"]):
            raise invalid("Skill entries do not match the manifest")
    except (KeyError, TypeError, SkillBundleError) as exc:
        raise invalid("Skill snapshot is malformed") from exc

    expected = {skill["name"]: skill for skill in manifest["skills"]}
    seen = set()
    total_bytes = 0
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {"name", "entry", "invocation", "content", "content_checksum"}:
            raise invalid("Skill entry fields are invalid")
        name = entry["name"]
        if not isinstance(name, str) or name not in expected or name in seen:
            raise invalid("Skill entry names are invalid or duplicated")
        seen.add(name)
        skill = expected[name]
        if entry["entry"] != skill["entry"] or entry["invocation"] != skill["invocation"]:
            raise invalid("Skill entry metadata does not match the manifest")
        content = entry["content"]
        if not isinstance(content, str) or "\0" in content:
            raise invalid("Skill entry content must be text without NUL")
        try:
            data = content.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise invalid("Skill entry content must be UTF-8") from exc
        if len(data) > MAX_SKILL_ENTRY_BYTES or entry["content_checksum"] != "sha256:" + hashlib.sha256(data).hexdigest():
            raise invalid("Skill entry size or checksum is invalid")
        total_bytes += len(data)
        if total_bytes > MAX_SKILL_ENTRIES_BYTES:
            raise invalid("Skill entries exceed the total size limit")
    if seen != set(expected):
        raise invalid("Skill entries are incomplete")

    try:
        home = provider_home.resolve(strict=True)
    except OSError as exc:
        raise invalid("Provider Home is unavailable") from exc
    if not home.is_dir():
        raise invalid("Provider Home is not a directory")
    skills_root = home / "skills"
    if skills_root.is_symlink():
        raise invalid("Provider Home skills path is unsafe")
    skills_root.mkdir(mode=0o700, exist_ok=True)
    automatic = []
    for entry in entries:
        directory = skills_root / entry["name"]
        if directory.is_symlink():
            raise invalid("Skill destination is unsafe")
        directory.mkdir(mode=0o700, exist_ok=True)
        frontmatter = (
            f"---\nname: {entry['name']}\n"
            f"description: Use the published {entry['name']} Nexa skill for this pull request review.\n"
        )
        if entry["invocation"] == "explicit":
            frontmatter += "disable-model-invocation: true\n"
        content = frontmatter + "---\n" + entry["content"]
        target = directory / "SKILL.md"
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        if provider_code == "codex" and entry["invocation"] == "explicit":
            agents = directory / "agents"
            agents.mkdir(mode=0o700, exist_ok=True)
            policy = agents / "openai.yaml"
            descriptor = os.open(policy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
                stream.write("policy:\n  allow_implicit_invocation: false\n")
        if entry["invocation"] == "automatic":
            automatic.append(entry["name"])
    return automatic

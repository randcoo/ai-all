import pytest

from app.modules.agent_runner.prompt_templates import (
    PromptTemplateError,
    canonical_checksum,
    render_prompt,
    validate_manifest,
)


def manifest(**overrides):
    value = {
        "kind": "PromptTemplate",
        "schema_version": 1,
        "key": "review-default",
        "version": 1,
        "status": "draft",
        "variables": {
            "repository": {"type": "string", "required": True},
            "pull_request_number": {"type": "integer", "required": True},
            "note": {"type": "string", "required": False},
        },
        "content": "Review {{repository}} PR #{{pull_request_number}}.{{note}}",
    }
    value.update(overrides)
    return value


def test_manifest_validation_and_undeclared_variable() -> None:
    assert validate_manifest(manifest())["kind"] == "PromptTemplate"
    with pytest.raises(PromptTemplateError):
        validate_manifest(manifest(unknown=True))
    with pytest.raises(PromptTemplateError):
        validate_manifest(manifest(kind="SkillBundle"))
    with pytest.raises(PromptTemplateError) as caught:
        validate_manifest(manifest(content="Review {{missing}}"))
    assert caught.value.code == "prompt_template.undeclared_variable"


def test_checksum_is_canonical_and_status_independent() -> None:
    first = manifest()
    second = dict(reversed(list(first.items())))
    assert canonical_checksum(first) == canonical_checksum(second)
    assert canonical_checksum(first) != canonical_checksum(manifest(content="Changed"))
    assert canonical_checksum(first) == canonical_checksum(manifest(status="published"))


def test_render_is_typed_single_pass_and_fails_closed() -> None:
    value = manifest()
    rendered = render_prompt(value, {"repository": "owner/repo", "pull_request_number": 7, "note": "{{repository}}"})
    assert rendered == "Review owner/repo PR #7.{{repository}}"

    with pytest.raises(PromptTemplateError) as missing:
        render_prompt(value, {"repository": "owner/repo"})
    assert missing.value.code == "prompt_template.missing_value"
    with pytest.raises(PromptTemplateError) as wrong_type:
        render_prompt(value, {"repository": "owner/repo", "pull_request_number": "7"})
    assert wrong_type.value.code == "prompt_template.type_mismatch"

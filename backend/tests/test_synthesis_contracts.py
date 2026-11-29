import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.modules.agent_runner.synthesis_contracts import (
    SynthesisValidationError,
    canonical_json,
    cluster_findings,
    content_hash,
    parse_synthesis_output,
)


JOB_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d1f"
TASK_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d20"
FINDING_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d21"
FINAL_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d25"
CLUSTER_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d23"
EXCERPT_ID = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d24"
HEAD_SHA = "0123456789abcdef0123456789abcdef01234567"


def input_payload():
    finding = {
        "id": FINDING_ID,
        "task_id": TASK_ID,
        "severity": "P1",
        "issue_type": "correctness",
        "title": "Raw title",
        "path": "src/a.py",
        "line": 4,
        "side": "RIGHT",
        "body": "Raw body",
        "suggestion": "Raw fix",
        "fingerprint": "sha256:2d7c6d7c48f5a0e913e0e1f1b5cefaed10f9ef6b539d3e753bf5900ae61f5858",
        "possible_duplicate": False,
    }
    return {
        "contract_version": 1,
        "job_id": JOB_ID,
        "head_sha": HEAD_SHA,
        "repository": {"full_name": "owner/repo", "base_branch": "main"},
        "pull_request": {"number": 7, "title": "PR", "body": "Description"},
        "diff": "diff --git a/src/a.py b/src/a.py\n+print(1)",
        "tasks": [{
            "id": TASK_ID,
            "role": "correctness",
            "required": True,
            "status": "completed",
            "summary": "Done",
            "provider_code": "qoder",
            "model_profile_id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d22",
            "model": "strong-model",
        }],
        "task_findings": [finding],
        "clusters": [{
            "cluster_id": CLUSTER_ID,
            "fingerprint": "sha256:2d7c6d7c48f5a0e913e0e1f1b5cefaed10f9ef6b539d3e753bf5900ae61f5858",
            "task_finding_ids": [FINDING_ID],
        }],
        "source_excerpts": [{
            "excerpt_id": EXCERPT_ID,
            "path": "src/a.py",
            "start_line": 3,
            "end_line": 5,
            "content": "line3\nline4\nline5",
        }],
        "policy": {
            "required_task_roles": ["correctness"],
            "enabled_issue_types": ["correctness", "security", "tests"],
            "allow_new_findings": True,
            "default_language": "en",
        },
    }


def output_payload():
    return {
        "contract_version": 1,
        "job_id": JOB_ID,
        "head_sha": HEAD_SHA,
        "summary": "One confirmed issue.",
        "decisions": [{
            "source_finding_id": FINDING_ID,
            "decision": "accepted",
            "target_final_id": FINAL_ID,
            "cluster_id": CLUSTER_ID,
            "rationale": "Confirmed by the diff.",
        }],
        "final_findings": [{
            "id": FINAL_ID,
            "severity": "P1",
            "issue_type": "correctness",
            "title": "Confirmed title",
            "path": "src/a.py",
            "line": 4,
            "side": "RIGHT",
            "body": "Confirmed body",
            "suggestion": "Confirmed fix",
            "confidence": 0.9,
            "needs_human_review": False,
            "source_type": "task",
            "evidence": [],
            "translations": {
                "zh": {"title": "中文标题", "body": "中文正文", "suggestion": "中文建议"},
                "ko": {"title": "한국어 제목", "body": "한국어 본문", "suggestion": "한국어 제안"},
            },
        }],
    }


def test_canonical_json_and_hash_are_stable() -> None:
    value = {"z": 1, "a": {"b": "中文"}}
    assert canonical_json(value) == '{"a":{"b":"中文"},"z":1}'
    assert content_hash(value) == "sha256:e865370afb4b38b9b75d545589046ba012ce558b1956f18b25509ee1a1a6ad8c"


def test_cluster_findings_groups_normalized_fingerprints() -> None:
    first = {"id": FINDING_ID, "fingerprint": "sha256:same"}
    second = {
        "id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d26",
        "fingerprint": "sha256:same",
    }
    third = {
        "id": "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d27",
        "fingerprint": "sha256:other",
    }
    clusters = cluster_findings([first, second, third])
    assert sorted(len(cluster["task_finding_ids"]) for cluster in clusters) == [1, 2]
    assert len({cluster["cluster_id"] for cluster in clusters}) == 2
    assert all(UUID(cluster["cluster_id"]) for cluster in clusters)


def test_contract_rejects_coerced_scalar_types() -> None:
    output = output_payload()
    output['final_findings'][0]['confidence'] = '0.9'
    with pytest.raises((SynthesisValidationError, ValidationError)):
        parse_synthesis_output(json.dumps(output), input_payload())
    output = output_payload()
    output['final_findings'][0]['needs_human_review'] = 'false'
    with pytest.raises((SynthesisValidationError, ValidationError)):
        parse_synthesis_output(json.dumps(output), input_payload())


def test_unknown_issue_taxonomy_is_rejected() -> None:
    output = output_payload()
    output['final_findings'][0]['issue_type'] = 'unknown_taxonomy'
    with pytest.raises(SynthesisValidationError) as caught:
        parse_synthesis_output(json.dumps(output), input_payload())
    assert any('issue_type' in error and 'policy' in error for error in caught.value.errors)


def test_valid_synthesis_output_is_accepted() -> None:
    result = parse_synthesis_output(json.dumps(output_payload()), input_payload())
    assert result.job_id == JOB_ID
    assert result.final_findings[0].id == FINAL_ID


def test_missing_source_decision_is_rejected() -> None:
    output = output_payload()
    output["decisions"] = []
    with pytest.raises(SynthesisValidationError) as caught:
        parse_synthesis_output(json.dumps(output), input_payload())
    assert "exactly one decision" in " ".join(caught.value.errors)


def test_valid_new_synthesis_finding_with_evidence_is_accepted() -> None:
    output = output_payload()
    output['decisions'] = [{
        'source_finding_id': FINDING_ID,
        'decision': 'rejected',
        'cluster_id': CLUSTER_ID,
        'rationale': 'Superseded by the evidence-backed synthesis finding.',
    }]
    finding = output['final_findings'][0]
    finding['source_type'] = 'synthesis'
    finding['needs_human_review'] = True
    finding['evidence'] = [{
        'excerpt_id': EXCERPT_ID,
        'path': 'src/a.py',
        'start_line': 3,
        'end_line': 5,
        'explanation': 'The changed line lacks validation.',
    }]
    result = parse_synthesis_output(json.dumps(output), input_payload())
    assert result.final_findings[0].source_type == 'synthesis'
    assert result.final_findings[0].needs_human_review is True


def test_new_finding_requires_evidence_and_human_review() -> None:
    output = output_payload()
    output["decisions"] = []
    finding = output["final_findings"][0]
    finding["source_type"] = "synthesis"
    finding["needs_human_review"] = False
    with pytest.raises((SynthesisValidationError, ValidationError)):
        parse_synthesis_output(json.dumps(output), input_payload())


def test_cross_cluster_merge_requires_evidence_and_human_review() -> None:
    source = input_payload()
    second_id = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d28"
    second_cluster = "0195f4c2-8a3e-7b10-9c2d-6e5a4b3c2d29"
    source["task_findings"].append({
        **source["task_findings"][0],
        "id": second_id,
        "fingerprint": "sha256:other",
    })
    source["clusters"].append({
        "cluster_id": second_cluster,
        "fingerprint": "sha256:other",
        "task_finding_ids": [second_id],
    })
    output = output_payload()
    output["decisions"].append({
        "source_finding_id": second_id,
        "decision": "merged",
        "target_final_id": FINAL_ID,
        "cluster_id": second_cluster,
        "rationale": "Same root cause.",
    })
    with pytest.raises(SynthesisValidationError) as caught:
        parse_synthesis_output(json.dumps(output), source)
    assert any("cross-cluster" in error for error in caught.value.errors)


def test_evidence_location_must_match_excerpt() -> None:
    output = output_payload()
    output["final_findings"][0]["evidence"] = [{
        "excerpt_id": EXCERPT_ID,
        "path": "src/a.py",
        "start_line": 2,
        "end_line": 5,
        "explanation": "Relevant code.",
    }]
    with pytest.raises(SynthesisValidationError) as caught:
        parse_synthesis_output(json.dumps(output), input_payload())
    assert any("evidence" in error and "excerpt" in error for error in caught.value.errors)

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.requirement import (
    GeneratedRequirements,
    RequirementCreate,
    RequirementReviewRequest,
)


def test_model_output_cannot_self_approve_or_omit_evidence() -> None:
    content = {
        "title": "Retrieve account",
        "description": "Expose the evidenced account operation.",
    }
    with pytest.raises(ValidationError):
        GeneratedRequirements.model_validate({"requirements": [content]})
    content["evidence_chunk_ids"] = [str(uuid4())]
    assert GeneratedRequirements.model_validate({"requirements": [content]}).requirements
    with pytest.raises(ValidationError):
        GeneratedRequirements.model_validate({"requirements": [{**content, "status": "APPROVED"}]})


def test_shared_quality_prompt_preserves_platform_schema_contract() -> None:
    from app.prompts.requirement_generation import PROMPT_VERSION, SYSTEM_INSTRUCTION

    assert PROMPT_VERSION == "requirements-v2-human-readable"
    assert "SOURCE CODE IS NOT ITSELF THE REQUIREMENT" in SYSTEM_INSTRUCTION
    assert "evidence_chunk_ids for exact supplied" in SYSTEM_INSTRUCTION
    assert "uncertainty_notes for evidence boundaries" in SYSTEM_INSTRUCTION
    assert "This schema is flat" in SYSTEM_INSTRUCTION


def test_manual_creation_cannot_select_ai_method_or_approval() -> None:
    with pytest.raises(ValidationError):
        RequirementCreate(title="Title", description="Description", generation_method="AI")
    with pytest.raises(ValidationError):
        RequirementCreate(title="Title", description="Description", status="APPROVED")


def test_merge_and_duplicate_require_explicit_review_evidence() -> None:
    with pytest.raises(ValidationError):
        RequirementReviewRequest(expected_version=1, action="DUPLICATE")
    with pytest.raises(ValidationError):
        RequirementReviewRequest(expected_version=1, action="MERGE")
    assert RequirementReviewRequest(expected_version=1, action="APPROVE").expected_version == 1


def test_persisted_requirement_content_uses_shared_plain_text_sanitizer() -> None:
    from app.schemas.requirement import RequirementContent
    from app.services.requirement_service import sanitized_content

    content = RequirementContent(
        title='<strong class="editor">Account retrieval</strong>',
        description="&lt;p&gt;Retrieve the supplied account.&lt;/p&gt;",
        acceptance_criteria=["Given an account,<br>when requested, its details are returned."],
    )
    cleaned = sanitized_content(content)
    assert cleaned.title == "Account retrieval"
    assert cleaned.description == "Retrieve the supplied account."
    assert cleaned.acceptance_criteria == [
        "Given an account,\nwhen requested, its details are returned."
    ]
    assert content.title.startswith("<strong")

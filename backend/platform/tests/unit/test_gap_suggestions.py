from uuid import uuid4

from app.integrations.llm.mock_provider import MockLLMProvider
from app.integrations.llm.structured_output import validated_generation
from app.prompts.coverage_gaps import SYSTEM_INSTRUCTION
from app.schemas.assistance import GapOutput


async def test_mock_gap_suggestions_only_use_supplied_requirement_behavior() -> None:
    requirement_id = str(uuid4())
    criterion = "Lock the account after five failed login attempts."
    payload = {
        "requirement": {
            "id": requirement_id,
            "description": criterion,
            "acceptance_criteria": [criterion],
        },
        "test_cases": [],
    }
    output, failures = await validated_generation(
        MockLLMProvider(), GapOutput, SYSTEM_INSTRUCTION, payload, "coverage_gaps"
    )
    assert failures == 0 and len(output.suggestions) == 1
    assert str(output.suggestions[0].requirement_id) == requirement_id
    assert output.suggestions[0].expected_result == criterion
    assert "unlock" not in output.model_dump_json().lower()
    payload["test_cases"] = [{"id": str(uuid4()), "expected_result": criterion}]
    covered, _ = await validated_generation(
        MockLLMProvider(), GapOutput, SYSTEM_INSTRUCTION, payload, "coverage_gaps"
    )
    assert covered.suggestions == []

from uuid import uuid4

from app.services.coverage_calculator import (
    MappingCoverageInput,
    RequirementCoverageInput,
    calculate_metrics,
)


def test_coverage_counts_unique_confirmed_requirements_only() -> None:
    first, second, third = uuid4(), uuid4(), uuid4()
    requirements = [
        RequirementCoverageInput(first, "HIGH", "accounts", "MANUAL"),
        RequirementCoverageInput(second, "LOW", "accounts", "MOCK"),
        RequirementCoverageInput(third, "LOW", "billing", "AI"),
    ]
    mappings = [
        MappingCoverageInput(first, "APPROVED", True, False),
        MappingCoverageInput(first, "MANUAL", True, True),
        MappingCoverageInput(second, "SUGGESTED", False, True),
        MappingCoverageInput(third, "REJECTED", False, True),
        MappingCoverageInput(third, "STALE", False, True),
    ]
    result = calculate_metrics(requirements, mappings)
    assert result.covered_requirements == 1 and result.coverage_percentage == 33.33
    assert result.requirements_with_automated_tests == 1
    assert result.automation_coverage_percentage == 33.33
    assert result.by_priority["HIGH"].coverage_percentage == 100
    assert (
        result.pending_suggested_mappings == result.rejected_mappings == result.stale_mappings == 1
    )
    assert set(result.uncovered_requirement_ids) == {second, third}


def test_no_approved_requirements_is_not_calculable() -> None:
    result = calculate_metrics([], [])
    assert result.status == "NOT_CALCULABLE"
    assert result.coverage_percentage is None and result.automation_coverage_percentage is None

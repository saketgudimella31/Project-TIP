from collections import Counter, defaultdict
from dataclasses import dataclass
from uuid import UUID

from app.schemas.coverage import CoverageGroup, CoverageMetrics

COVERAGE_VERSION = "approved-mapping-v1"
MAPPING_CRITERIA = (
    "Approved requirement; APPROVED or MANUAL mapping with a recorded tester; "
    "matching requirement/test-case versions; active non-archived test case with steps. "
    "Suggestions and gap scenarios receive no coverage credit."
)


@dataclass(frozen=True)
class RequirementCoverageInput:
    id: UUID
    priority: str
    module: str
    source: str


@dataclass(frozen=True)
class MappingCoverageInput:
    requirement_id: UUID
    status: str
    confirmed: bool
    automated: bool


def calculate_metrics(
    requirements: list[RequirementCoverageInput], mappings: list[MappingCoverageInput]
) -> CoverageMetrics:
    requirement_ids = {row.id for row in requirements}
    covered = {
        row.requirement_id
        for row in mappings
        if row.confirmed and row.requirement_id in requirement_ids
    }
    automated = {
        row.requirement_id
        for row in mappings
        if row.confirmed and row.automated and row.requirement_id in requirement_ids
    }
    total = len(requirement_ids)

    def breakdown(attribute: str) -> dict[str, CoverageGroup]:
        groups: dict[str, set[UUID]] = defaultdict(set)
        for requirement in requirements:
            groups[getattr(requirement, attribute)].add(requirement.id)
        return {
            key: CoverageGroup(
                approved_requirements=len(ids),
                covered_requirements=len(ids & covered),
                coverage_percentage=round(len(ids & covered) * 100 / len(ids), 2),
            )
            for key, ids in sorted(groups.items())
        }

    statuses = Counter(row.status for row in mappings)
    return CoverageMetrics(
        status="CALCULATED" if total else "NOT_CALCULABLE",
        total_approved_requirements=total,
        covered_requirements=len(covered),
        uncovered_requirements=total - len(covered),
        coverage_percentage=round(len(covered) * 100 / total, 2) if total else None,
        requirements_with_automated_tests=len(automated),
        automation_coverage_percentage=round(len(automated) * 100 / total, 2) if total else None,
        by_priority=breakdown("priority"),
        by_module=breakdown("module"),
        by_source=breakdown("source"),
        pending_suggested_mappings=statuses["SUGGESTED"],
        rejected_mappings=statuses["REJECTED"],
        stale_mappings=statuses["STALE"],
        uncovered_requirement_ids=sorted(requirement_ids - covered, key=str),
        mapping_criteria=MAPPING_CRITERIA,
        coverage_version=COVERAGE_VERSION,
    )

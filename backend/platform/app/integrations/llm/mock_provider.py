from typing import Any

from app.core.domain_errors import LLMResponseValidationError
from app.integrations.llm.base import ModelMetadata, ProviderHealth
from app.schemas.assistance import GapCandidate
from app.schemas.requirement import CandidateRequirement
from app.services.similarity import normalized


class MockLLMProvider:
    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(
            provider="mock", model_identifier=type(self).__name__, model_version="1", mode="mock"
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider="mock",
            mode="mock",
            configured=True,
            connected=False,
            message="Mock model API linked; no external model connection.",
        )

    async def generate(
        self,
        system: str,
        payload: dict[str, Any],
        schema: dict[str, Any],
        task: str,
        repair: bool = False,
    ) -> object:
        if task == "coverage_gaps":
            requirement = payload["requirement"]
            tests = payload.get("test_cases", [])
            evidence_text = normalized(" ".join(str(test) for test in tests))
            criteria = (
                requirement.get("acceptance_criteria")
                or requirement.get("validation_rules")
                or [requirement["description"]]
            )
            suggestions = []
            for criterion in criteria[:20]:
                if normalized(criterion) and normalized(criterion) in evidence_text:
                    continue
                gap_candidate = GapCandidate(
                    requirement_id=requirement["id"],
                    title=("Verify: " + criterion)[:300],
                    scenario=criterion,
                    rationale=(
                        "The stated behavior is not explicitly found in the supplied test text; "
                        "tester validation is required."
                    ),
                    steps=["Exercise the stated requirement behavior using tester-approved data."],
                    expected_result=criterion[:4000],
                    confidence_score=0.35,
                    cited_test_case_ids=[test["id"] for test in tests],
                    uncertainty_notes=[
                        "Deterministic mock suggestion, not a proven gap.",
                        "Text comparison cannot establish complete behavioral test coverage.",
                    ],
                )
                suggestions.append(gap_candidate.model_dump(mode="json"))
            return {"suggestions": suggestions}
        if task != "requirements":
            raise LLMResponseValidationError()
        evidence = payload.get("evidence", [])
        selected = [item for item in evidence if item.get("component_type") == "endpoint"]
        selected = selected or evidence[:1]
        candidates = []
        for item in selected[:20]:
            name = item.get("related_symbol") or item["relative_path"]
            endpoint = item.get("related_endpoint")
            description = (
                (
                    f"The system exposes the operation {name} at {endpoint}, "
                    "as defined in the supplied evidence."
                )
                if endpoint
                else (
                    f"Candidate behavior associated with {name}; "
                    "the supplied evidence requires tester interpretation."
                )
            )
            candidate = CandidateRequirement(
                title=f"Review {name}"[:300],
                description=description,
                related_module=item.get("parent_module", "")[:200] or None,
                related_api_endpoint=endpoint,
                evidence_chunk_ids=[item["id"]],
                confidence_score=0.35,
                acceptance_criteria=[f"The cited evidence defines {name}."] if endpoint else [],
                uncertainty_notes=[
                    "Deterministic mock output, not a live model conclusion.",
                    "Actors, business outcomes, and completeness require human validation.",
                ],
            )
            candidates.append(candidate.model_dump(mode="json"))
        return {"requirements": candidates}

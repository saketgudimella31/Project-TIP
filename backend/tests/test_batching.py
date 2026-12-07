import hashlib

import pytest

from tip.batching import AnalysisAccumulator, iter_artifact_batches
from tip.consolidation import consolidate_analysis
from tip.models import Artifact, InputContext, SupportingInputs
from tip.validation import (
    CHUNK_RELATIVE_CITATION_WARNING,
    INVALID_DIAGRAM_WARNING,
    OMITTED_LINE_CITATION_WARNING,
    OMITTED_SECTION_CITATION_WARNING,
    validate_merged_result,
    validate_result,
)

from .fixtures import SyntheticConsolidationGateway, sample_result


def context():
    return InputContext(
        analysisMode="INCREMENTAL", inputType="LOCAL_FILES", sourceProvider=None,
        repository=None, branch=None, selectedPath=None, analysisFocus="order status",
        supportingInputs=SupportingInputs(
            designDocumentsProvided=False, jiraUserStoriesProvided=False,
            rawRequirementsProvided=False,
        ),
    )


def artifact(path: str, content: str) -> Artifact:
    return Artifact(
        sourceType="CODE", sourceName=path, content=content, filePath=path,
        sha256=hashlib.sha256(content.encode()).hexdigest(),
    )


def test_artifact_batches_preserve_content_and_original_line_offsets():
    source = artifact("src/orders.py", "a = 1\nb = 2\nc = 3\nd = 4\n")

    batches = list(iter_artifact_batches(
        [source], max_files=5, max_characters=12,
    ))
    parts = [item for batch in batches for item in batch]

    assert len(batches) == 2
    assert [item.lineOffset for item in parts] == [0, 2]
    assert "".join(item.content for item in parts) == source.content
    assert all(len(item.content) <= 12 for item in parts)


def test_exact_duplicate_candidates_preserve_evidence_uncertainty_and_inputs():
    from copy import deepcopy

    from tip.requirement_normalizer import merge_exact_duplicate_candidates

    first = {
        "name": "Parameter string construction", "requirement": "Construct the reporting parameters.",
        "sourceEvidence": [{"filePath": "Report.java", "lineStart": 330, "evidenceDescription": "Setup"}],
        "validationNotes": "", "implementationEvidenceStatus": "IMPLEMENTATION_EVIDENCED",
        "evidenceStatus": "VERIFIED", "candidateReferences": ["candidate-a"],
    }
    second = deepcopy(first)
    second.update({
        "name": "Parameter String Construction", "validationNotes": "Execution is not visible.",
        "implementationEvidenceStatus": "IMPLEMENTATION_PARTIALLY_EVIDENCED",
        "evidenceStatus": "PARTIALLY_EVIDENCED", "candidateReferences": ["candidate-b"],
    })
    second["sourceEvidence"][0]["lineStart"] = 331
    original = deepcopy([first, second])
    result = merge_exact_duplicate_candidates([first, second])
    assert len(result) == 1
    assert len(result[0]["sourceEvidence"]) == 2
    assert result[0]["candidateReferences"] == ["candidate-a", "candidate-b"]
    assert result[0]["implementationEvidenceStatus"] == "IMPLEMENTATION_PARTIALLY_EVIDENCED"
    assert result[0]["evidenceStatus"] == "PARTIALLY_EVIDENCED"
    assert result[0]["validationNotes"] == "Execution is not visible."
    assert [first, second] == original


def test_exact_normalization_keeps_distinct_conditions_and_acceptance_criteria():
    from tip.requirement_normalizer import merge_exact_duplicate_candidates

    candidates = [
        {"name": "Amount", "requirement": "Amount < 100", "acceptanceCriterion": "Accept"},
        {"name": "Amount", "requirement": "Amount > 100", "acceptanceCriterion": "Accept"},
        {"name": "Amount", "requirement": "Amount < 100", "acceptanceCriterion": "Reject"},
    ]
    assert len(merge_exact_duplicate_candidates(candidates)) == 3


def test_final_consolidation_merges_semantic_members_without_promoting_evidence():
    analysis_context = context()
    source = artifact("report.py", "def cleanup(): pass")
    result = sample_result("Reporting", analysis_context, [source])
    first = result.highLevelRequirements[0]
    second = first.model_copy(deep=True, update={
        "id": "HLR-002", "capability": "Release database handles",
        "implementationEvidenceStatus": "IMPLEMENTATION_PARTIALLY_EVIDENCED",
        "validationNotes": "Exception-path cleanup is not fully supplied.",
    })
    result.highLevelRequirements.append(second)
    result.requirementsToDesignTraceability.append(result.requirementsToDesignTraceability[0].model_copy(
        deep=True, update={"requirementId": "HLR-002"},
    ))
    result.limitations = ["Only one chunk was reviewed.", "Only one source fragment was reviewed."]
    result.warnings = [
        "TIP regenerated a model batch after schema or evidence validation failed; repaired.",
        "TIP normalized model field placement: empty leaf childRequirements. No requirement claims were added.",
    ]
    original = result.model_dump()

    def complete(prompt, payload, **kwargs):
        assert len(payload["candidates"]) == 2
        assert len(payload["reviewSources"]) == 2
        return {
            "executiveSummary": "The supplied code describes reporting resource cleanup.",
            "businessSummary": "Resource cleanup is evidenced; exception handling requires review.",
            "capabilities": [{
                "kind": "TECHNICAL", "name": "Database Resource Management",
                "requirement": "The component shall release database resources after processing.",
                "acceptanceCriterion": "When processing ends, the evidenced database resources are released.",
                "members": ["HLR-001", "HLR-002"], "children": [],
            }],
            "reviewItems": [{"text": "Coverage is limited to the supplied source.", "sources": [0, 1]}],
        }

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert result.model_dump() == original
    assert len(merged.nonFunctionalRequirements) == 1
    requirement = merged.nonFunctionalRequirements[0]
    assert requirement.id == "TR-001"
    assert requirement.implementationEvidenceStatus == "IMPLEMENTATION_PARTIALLY_EVIDENCED"
    assert "Exception-path" in requirement.validationNotes
    assert merged.requirementsToDesignTraceability[0].sourceEvidence == requirement.sourceEvidence
    assert len(merged.limitations) == 1
    assert merged.warnings == []
    assert audit["candidateMappings"][0]["candidateReferences"] == ["HLR-001", "HLR-002"]
    assert original["warnings"][0] in audit["originalReviewSources"]
    assert original["warnings"][1] in audit["originalReviewSources"]


@pytest.mark.parametrize("references", [[0], [0, 0, 1], [0, 1, 7], [1, 2]])
def test_consolidation_repairs_review_references_without_regenerating_requirements(references):
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    result.limitations = ["Only the supplied source was inspected.", "The database procedure definition is unavailable."]
    original = result.model_dump()
    calls = []

    def complete(prompt, payload, **kwargs):
        calls.append(payload)
        if len(calls) == 1:
            return {
                "executiveSummary": "The supplied source displays orders.",
                "businessSummary": "Order status is displayed.",
                "capabilities": [{
                    "kind": "FUNCTIONAL", "name": "Orders", "requirement": "Display order status.",
                    "acceptanceCriterion": "Given an order, its current status is displayed.",
                    "members": ["HLR-001"], "children": [],
                }],
                "reviewItems": [{"text": "Source and database coverage need review.", "sources": references}],
            }
        assert "candidates" not in payload
        assert [item["reference"] for item in payload["reviewSources"]] == [0, 1]
        assert payload["referenceErrors"]
        assert kwargs["max_output_tokens"] == 4096
        return {"reviewItems": [{"text": "Source and database coverage need review.", "sources": [0, 1]}]}

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert len(calls) == 2
    assert merged.highLevelRequirements[0].requirement == "Display order status."
    assert merged.limitations == ["Source and database coverage need review."]
    assert audit["reviewCorrectionAttempts"] == 1
    assert audit["reviewSourceMappings"] == [{"text": merged.limitations[0], "sources": [0, 1]}]
    assert result.model_dump() == original


@pytest.mark.parametrize("correction", [
    {"reviewItems": []},
    {"reviewItems": [{"text": "Coverage needs review.", "sources": []}]},
    {"unexpected": "not the review response schema"},
])
def test_review_correction_validates_each_response_and_can_use_second_attempt(correction):
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    result.limitations = ["Only the supplied source was inspected."]
    calls = []

    def complete(prompt, payload, **kwargs):
        calls.append(payload)
        if len(calls) == 1:
            return {
                "executiveSummary": "Orders.", "businessSummary": "Orders.",
                "capabilities": [{
                    "kind": "FUNCTIONAL", "name": "Orders", "requirement": "Display order status.",
                    "acceptanceCriterion": "Order status is displayed.", "members": ["HLR-001"], "children": [],
                }], "reviewItems": [],
            }
        if len(calls) == 2:
            return correction
        return {"reviewItems": [{"text": "Coverage is limited to the supplied source.", "sources": [0]}]}

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert len(calls) == 3 and audit["reviewCorrectionAttempts"] == 2
    assert merged.limitations == ["Coverage is limited to the supplied source."]


def test_consolidation_retains_null_guard_as_evidence_not_requirement():
    result = sample_result("Orders", context(), [artifact("orders.py", "if call: pass")])
    result.highLevelRequirements[0].capability = "Null-guarded call handling"
    plan = {
        "executiveSummary": "The fragment does not establish an independent capability.",
        "businessSummary": "The protected operation is not supplied.",
        "capabilities": [], "reviewItems": [],
        "evidenceOnly": [{"members": ["HLR-001"], "reason": "The guarded operation needs further evidence."}],
    }
    merged, audit = consolidate_analysis(result, lambda *args, **kwargs: plan, output_cap=4096)
    assert not merged.highLevelRequirements
    assert not merged.nonFunctionalRequirements
    assert audit["evidenceOnly"][0]["candidateReferences"] == ["HLR-001"]
    assert audit["evidenceOnly"][0]["candidates"][0]["sourceEvidence"]


def test_consolidation_normalizes_duplicates_and_reconciles_final_scope():
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    result.highLevelRequirements.append(result.highLevelRequirements[0].model_copy(deep=True, update={"id": "HLR-002"}))
    result.analysisScope.analyzedCodeFiles = 4
    result.limitations = ["Only one Java file was retrieved in this batch.", "Only two Java files were analyzed in this batch."]

    def complete(prompt, payload, **kwargs):
        assert len(payload["candidates"]) == 1
        assert payload["finalScope"]["analyzedCodeFiles"] == 4
        return {
            "executiveSummary": "<strong>Four files support the final analysis.</strong>",
            "businessSummary": "Order status is displayed.",
            "capabilities": [{
                "kind": "FUNCTIONAL", "name": "Orders", "requirement": "<p>Display orders.</p>",
                "acceptanceCriterion": "Given orders, when requested, then their status is displayed.",
                "members": ["HLR-001"], "children": [],
            }],
            "reviewItems": [{"text": "Coverage is limited to the four supplied files; class counts are unavailable.", "sources": [0, 1, 2]}],
        }

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert merged.analysisScope.analyzedCodeFiles == 4
    assert len(merged.limitations) == 1
    assert "Only one Java" not in str(merged.model_dump())
    assert "Only two Java" not in str(merged.model_dump())
    assert merged.highLevelRequirements[0].requirement == "Display orders."
    assert audit["candidateMappings"][0]["candidateReferences"] == ["HLR-001", "HLR-002"]


@pytest.mark.parametrize("defect", ["duplicate_id", "trace_order", "duplicate_meaning", "markup"])
def test_final_validation_rejects_inconsistent_results(defect):
    from tip.consolidation import FinalAnalysisValidationError, validate_final_analysis

    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    if defect == "duplicate_id":
        result.highLevelRequirements.append(result.highLevelRequirements[0].model_copy(deep=True))
    elif defect == "trace_order":
        result.requirementsToDesignTraceability[0].requirementId = "unknown"
    elif defect == "duplicate_meaning":
        result.highLevelRequirements.append(result.highLevelRequirements[0].model_copy(deep=True, update={"id": "HLR-002"}))
        result.requirementsToDesignTraceability.append(result.requirementsToDesignTraceability[0].model_copy(deep=True, update={"requirementId": "HLR-002"}))
    else:
        result.executiveSummary = '<strong data-lexical-text="true">Orders</strong>'
    with pytest.raises(FinalAnalysisValidationError):
        validate_final_analysis(result)


@pytest.mark.parametrize("defect, errors", [
    ("missing", {"missing": ["HLR-001"], "duplicate": [], "unknown": []}),
    ("unknown", {"missing": ["HLR-001"], "duplicate": [], "unknown": ["unknown"]}),
    ("duplicate", {"missing": [], "duplicate": ["HLR-001"], "unknown": []}),
    ("parent-child", {"missing": [], "duplicate": ["HLR-001"], "unknown": []}),
    ("merged-alias", {"missing": ["HLR-001"], "duplicate": [], "unknown": ["HLR-002"]}),
])
def test_consolidation_repairs_candidate_accounting_without_losing_evidence(defect, errors):
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    if defect == "merged-alias":
        result.highLevelRequirements.append(result.highLevelRequirements[0].model_copy(deep=True, update={"id": "HLR-002"}))
        result.requirementsToDesignTraceability.append(result.requirementsToDesignTraceability[0].model_copy(
            deep=True, update={"requirementId": "HLR-002"},
        ))
    original = result.model_dump()
    calls = []

    def complete(prompt, payload, **kwargs):
        calls.append(payload)
        plan = SyntheticConsolidationGateway().complete_json(prompt, payload, **kwargs)
        if len(calls) == 1:
            capability = plan["capabilities"][0]
            if defect == "missing":
                plan["capabilities"] = []
            elif defect == "unknown":
                capability["members"] = ["unknown"]
            elif defect == "duplicate":
                capability["members"] *= 2
            elif defect == "parent-child":
                capability["children"] = [{
                    key: capability[key] for key in ("name", "requirement", "acceptanceCriterion", "members")
                }]
            else:
                capability["members"] = ["HLR-002"]
        else:
            assert payload["candidateReferenceErrors"] == errors
            assert payload["previousPlan"]
            assert payload["candidates"] == calls[0]["candidates"]
            assert payload["finalScope"] == calls[0]["finalScope"]
            assert kwargs["max_output_tokens"] == 4096
        return plan

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert len(calls) == 2
    assert audit["candidateCorrectionAttempts"] == 1
    assert audit["candidateMappings"][0]["candidateReferences"] == (
        ["HLR-001", "HLR-002"] if defect == "merged-alias" else ["HLR-001"]
    )
    assert merged.highLevelRequirements[0].sourceEvidence == result.highLevelRequirements[0].sourceEvidence
    assert merged.requirementsToDesignTraceability[0].sourceEvidence == merged.highLevelRequirements[0].sourceEvidence
    assert result.model_dump() == original


def test_candidate_correction_revalidates_schema_before_using_second_attempt():
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    calls = []

    def complete(prompt, payload, **kwargs):
        calls.append(payload)
        plan = SyntheticConsolidationGateway().complete_json(prompt, payload, **kwargs)
        if len(calls) == 1:
            plan["capabilities"] = []
        elif len(calls) == 2:
            return {"unexpected": "not the consolidation response schema"}
        else:
            assert "schema" in payload["candidateReferenceErrors"]
            assert payload["candidates"] == calls[0]["candidates"]
        return plan

    merged, audit = consolidate_analysis(result, complete, output_cap=4096)
    assert len(calls) == 3 and audit["candidateCorrectionAttempts"] == 2
    assert len(merged.highLevelRequirements) == 1


@pytest.mark.parametrize("members", [[], ["unknown"], ["HLR-001", "HLR-001"]])
def test_final_consolidation_rejects_missing_unknown_or_duplicate_members(members):
    result = sample_result("Orders", context(), [artifact("orders.py", "def orders(): pass")])
    plan = {
        "executiveSummary": "Orders.", "businessSummary": "Orders.",
        "capabilities": [{
            "kind": "FUNCTIONAL", "name": "Orders", "requirement": "Display orders.",
            "acceptanceCriterion": "Orders are displayed.", "members": members, "children": [],
        }], "reviewItems": [],
    }
    calls = []

    def complete(prompt, payload, **kwargs):
        calls.append(payload)
        return plan

    with pytest.raises(ValueError, match="after 2 correction attempts; no report was published"):
        consolidate_analysis(result, complete, output_cap=4096)
    assert len(calls) == 3


def test_accumulator_merges_batch_evidence_diagrams_and_traceability():
    analysis_context = context()
    artifacts = [
        artifact("src/orders.py", "def order_status(): return 'ready'\n"),
        artifact("src/payments.py", "def authorize(): return True\n"),
    ]
    accumulator = AnalysisAccumulator()

    for item in artifacts:
        batch_result = sample_result(
            "Orders", analysis_context, [item], with_diagram=True,
        )
        validate_result(batch_result, [item], analysis_context, "Orders")
        accumulator.add(batch_result)

    merged = accumulator.finish(
        analysis_context, expected_code_files=2, expected_supporting_artifacts=0,
    )
    validate_merged_result(
        merged, analysis_context, "Orders",
        expected_code_files=2, expected_supporting_artifacts=0,
    )

    assert [item.relativePath for item in merged.codebaseInventory] == [
        "src/orders.py", "src/payments.py",
    ]
    assert len(merged.highLevelRequirements[0].sourceEvidence) == 2
    assert len(merged.umlDiagrams.componentDiagram.sourceEvidence) == 2
    assert merged.requirementsToDesignTraceability[0].relevantGeneratedDiagrams == [
        "Synthetic order-status component",
    ]
    assert merged.analysisScope.analyzedCodeFiles == 2
    assert merged.analysisScope.analysisBatchCount == 2


def test_validation_synchronizes_repeated_traceability_fields():
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    result = sample_result("Orders", analysis_context, [source])
    requirement = result.highLevelRequirements[0]
    trace = result.requirementsToDesignTraceability[0]
    trace.requirementSummary = "An inconsistent summary"
    trace.requirementOrigin = []
    trace.sourceEvidence = []
    trace.implementationEvidenceStatus = "IMPLEMENTATION_NOT_EVIDENCED"
    trace.validationStatus = "PARTIALLY_EVIDENCED"

    validate_result(result, [source], analysis_context, "Orders")

    assert trace.requirementSummary == requirement.requirement
    assert trace.requirementOrigin == requirement.requirementOrigin
    assert trace.sourceEvidence == requirement.sourceEvidence
    assert trace.implementationEvidenceStatus == requirement.implementationEvidenceStatus
    assert trace.validationStatus == requirement.evidenceStatus
    assert result.warnings == [
        "Repeated traceability details were synchronized from their linked requirements "
        "because the model output disagreed.",
    ]
    accumulator = AnalysisAccumulator()
    accumulator.add(result)
    merged = accumulator.finish(
        analysis_context, expected_code_files=1, expected_supporting_artifacts=0,
    )
    validate_merged_result(
        merged, analysis_context, "Orders",
        expected_code_files=1, expected_supporting_artifacts=0,
    )
    assert result.warnings[0] in merged.warnings


def test_invalid_generated_diagram_is_omitted_without_failing_analysis():
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    result = sample_result("Orders", analysis_context, [source], with_diagram=True)
    result.umlDiagrams.componentDiagram.mermaid = "unsupportedDiagram"
    valid_sequence = result.umlDiagrams.componentDiagram.model_copy(update={
        "title": "Valid order sequence",
        "mermaid": "sequenceDiagram\n participant User\n User->>User: submit\n",
    })
    invalid_sequence = result.umlDiagrams.componentDiagram.model_copy(update={
        "title": "Invalid order sequence",
        "mermaid": "unsupportedDiagram",
    })
    result.umlDiagrams.sequenceDiagrams = [invalid_sequence, valid_sequence]
    result.requirementsToDesignTraceability[0].relevantGeneratedDiagrams.extend([
        "Invalid order sequence", "sequenceDiagrams[0]",
        "Valid order sequence", "sequenceDiagrams[1]",
    ])

    validate_result(result, [source], analysis_context, "Orders")

    assert not result.umlDiagrams.componentDiagram.generated
    assert [item.title for item in result.umlDiagrams.sequenceDiagrams] == [
        "Valid order sequence",
    ]
    assert result.requirementsToDesignTraceability[0].relevantGeneratedDiagrams == [
        "Valid order sequence", "sequenceDiagrams[0]",
    ]
    assert INVALID_DIAGRAM_WARNING in result.warnings

    accumulator = AnalysisAccumulator()
    accumulator.add(result)
    merged = accumulator.finish(
        analysis_context, expected_code_files=1, expected_supporting_artifacts=0,
    )
    validate_merged_result(
        merged, analysis_context, "Orders",
        expected_code_files=1, expected_supporting_artifacts=0,
    )
    assert not merged.umlDiagrams.componentDiagram.generated
    assert [item.title for item in merged.umlDiagrams.sequenceDiagrams] == [
        "Valid order sequence",
    ]
    assert INVALID_DIAGRAM_WARNING in merged.warnings


def test_validation_converts_chunk_relative_line_citations():
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    source.lineOffset = 40
    result = sample_result("Orders", analysis_context, [source])
    evidence = result.highLevelRequirements[0].sourceEvidence[0]
    evidence.lineStart = 1
    evidence.lineEnd = 1

    validate_result(result, [source], analysis_context, "Orders")

    assert evidence.lineStart == 41
    assert evidence.lineEnd == 41
    assert CHUNK_RELATIVE_CITATION_WARNING in result.warnings


def test_validation_omits_unverifiable_line_citation_without_failing():
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    result = sample_result("Orders", analysis_context, [source])
    evidence = result.highLevelRequirements[0].sourceEvidence[0]
    evidence.lineStart = 999
    evidence.lineEnd = 999

    validate_result(result, [source], analysis_context, "Orders")

    assert evidence.lineStart is None
    assert evidence.lineEnd is None
    assert OMITTED_LINE_CITATION_WARNING in result.warnings


@pytest.mark.parametrize("section, expected", [
    ("def order_status", "def order_status"),
    ("3.2 Order processing", None),
])
def test_validation_handles_section_citations_without_inventing_headings(section, expected):
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    result = sample_result("Orders", analysis_context, [source])
    requirement = result.highLevelRequirements[0]
    requirement.sourceEvidence[0].section = section
    original_description = requirement.sourceEvidence[0].evidenceDescription

    validate_result(result, [source], analysis_context, "Orders")

    assert requirement.sourceEvidence[0].section == expected
    assert requirement.sourceEvidence[0].filePath == source.filePath
    assert requirement.sourceEvidence[0].evidenceDescription == original_description
    assert result.requirementsToDesignTraceability[0].sourceEvidence == requirement.sourceEvidence
    assert (OMITTED_SECTION_CITATION_WARNING in result.warnings) == (expected is None)
    accumulator = AnalysisAccumulator()
    accumulator.add(result)
    merged = accumulator.finish(
        analysis_context, expected_code_files=1, expected_supporting_artifacts=0,
    )
    assert (OMITTED_SECTION_CITATION_WARNING in merged.warnings) == (expected is None)


def test_unverifiable_section_does_not_allow_unknown_evidence_source():
    analysis_context = context()
    source = artifact("src/orders.py", "def order_status(): return 'ready'\n")
    result = sample_result("Orders", analysis_context, [source])
    evidence = result.highLevelRequirements[0].sourceEvidence[0]
    evidence.sourceName = "missing.docx"
    evidence.section = "3.2 Order processing"

    with pytest.raises(ValueError, match="unknown evidence source"):
        validate_result(result, [source], analysis_context, "Orders")
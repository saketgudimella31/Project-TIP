import io
import json
import os
from datetime import datetime
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.image import Image
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .models import APPLICATION_PENDING, AnalysisResult
from .utils.text_sanitizer import sanitize_analysis_text, sanitize_generated_text as strip_html

QTEST_COLUMNS = (
    "Id", "Name", "Attachments", "Status", "Type", "Description", "Priority",
    "Target Release/Build", "Assigned To", "Application", "Requirement ID",
    "Testable", "Project Details", "Sprint", "Vera Id",
    "Vera Approval Status", "Vera Pending Tasks", "Vera Revision",
    "Vera Approval Route", "Vera Rejection Reason", "Parent Requirement ID",
    "Requirement Level", "Evidence Status", "Source Reference",
    "Implementation Verified", "Review Required",
)


@dataclass(frozen=True)
class OutputBundle:
    document: bytes
    canonical_json: bytes
    qtest_xlsx: bytes


def _sources(requirement: dict) -> list[dict]:
    records = []
    for evidence in requirement.get("sourceEvidence", []):
        symbol = evidence.get("symbol") or ""
        records.append({
            "evidenceType": (
                "CODE" if evidence.get("sourceType") == "CODE"
                else "SUPPORTING_ARTIFACT"
            ),
            "sourceName": evidence["sourceName"],
            "sourceFile": evidence.get("filePath") or evidence["sourceName"],
            "sourceClass": None,
            "sourceMethod": None,
            "sourceSymbol": symbol or None,
            "sourceBranch": None,
            "startLine": evidence.get("lineStart"),
            "endLine": evidence.get("lineEnd"),
            "sectionName": evidence.get("section") or evidence.get("worksheet"),
            "pageNumber": None,
            "evidenceExcerpt": None,
            "evidenceDescription": evidence["evidenceDescription"],
        })
    return records


def canonical_requirements(result: AnalysisResult) -> dict:
    result = AnalysisResult.model_validate(sanitize_analysis_text(result.model_dump()))
    source_code_supplied = bool(
        result.analysisScope.analyzedCodeFiles or result.codebaseInventory
    )
    supporting_supplied = bool(
        result.analysisScope.analyzedSupportingArtifacts
        or result.supportingArtifactInventory
    )
    if source_code_supplied and supporting_supplied:
        mode = "COMBINED"
    elif source_code_supplied:
        mode = "CODEBASE"
    else:
        mode = "DOCUMENTS"

    requirements = []
    for kind, records in (
        ("FUNCTIONAL", result.highLevelRequirements),
        ("NON_FUNCTIONAL", result.nonFunctionalRequirements),
    ):
        for requirement in records:
            requirement_id = requirement.id
            evidence = _sources(requirement.model_dump())
            requirement_data = requirement.model_dump()
            implementation_verified = (
                source_code_supplied
                and requirement_data["implementationEvidenceStatus"]
                == "IMPLEMENTATION_EVIDENCED"
                and requirement_data["evidenceStatus"] == "VERIFIED"
                and any(item["evidenceType"] == "CODE" for item in evidence)
            )
            implementation_partial = (
                source_code_supplied
                and (
                    requirement_data["implementationEvidenceStatus"] == "IMPLEMENTATION_PARTIALLY_EVIDENCED"
                    or requirement_data["evidenceStatus"] == "PARTIALLY_EVIDENCED"
                )
                and any(item["evidenceType"] == "CODE" for item in evidence)
            )
            parent = {
                "requirementId": requirement_id,
                "parentRequirementId": None,
                "requirementLevel": "PARENT",
                "name": requirement_data.get("capability")
                or requirement_data.get("category", requirement_id),
                "description": requirement_data["requirement"],
                "validationNotes": requirement_data["validationNotes"],
                "module": None,
                "status": "Draft for Human Validation",
                "type": kind,
                "priority": requirement_data["priority"],
                "testable": bool(requirement_data["acceptanceCriterion"].strip()),
                "businessObjective": None,
                "businessOutcome": None,
                "preconditions": [],
                "mainFlow": [],
                "alternateFlows": [],
                "exceptionFlows": [],
                "acceptanceCriteria": [
                    requirement_data["acceptanceCriterion"].strip()
                ] if requirement_data["acceptanceCriterion"].strip() else [],
                "businessRules": [],
                "postconditions": [],
                "evidenceReferences": evidence,
                "origin": _origin(evidence),
                "evidenceStatus": (
                    "PARTIAL_EVIDENCE" if implementation_partial or requirement_data["evidenceStatus"] == "PARTIALLY_EVIDENCED"
                    else "IMPLEMENTATION_EVIDENCED" if implementation_verified
                    else "NOT_IMPLEMENTATION_VERIFIED"
                ),
                "implementationVerified": implementation_verified,
                "implementationVerification": (
                    "PARTIAL" if implementation_partial
                    else "YES" if implementation_verified else "NO"
                ),
                "suggestedTestScenarios": [],
                "reviewRequired": True,
                "children": [],
            }
            for index, child in enumerate(requirement_data.get("childRequirements", []), 1):
                child_status = child["implementationEvidenceStatus"]
                child_evidence = _sources(child)
                child_implemented = (
                    source_code_supplied
                    and child_status == "IMPLEMENTATION_EVIDENCED"
                    and child["evidenceStatus"] == "VERIFIED"
                    and any(item["evidenceType"] == "CODE" for item in child_evidence)
                )
                child_partial = (
                    source_code_supplied
                    and (
                        child_status == "IMPLEMENTATION_PARTIALLY_EVIDENCED"
                        or child["evidenceStatus"] == "PARTIALLY_EVIDENCED"
                    )
                    and any(item["evidenceType"] == "CODE" for item in child_evidence)
                )
                child_id = f"{requirement_id}.{index}"
                child_record = {
                    **parent,
                    "requirementId": child_id,
                    "parentRequirementId": requirement_id,
                    "requirementLevel": "CHILD",
                    "name": child["name"],
                    "description": child["requirement"],
                    "validationNotes": child["validationNotes"],
                    "priority": child["priority"],
                    "testable": bool(child["acceptanceCriterion"].strip()),
                    "acceptanceCriteria": [child["acceptanceCriterion"]]
                    if child["acceptanceCriterion"] else [],
                    "evidenceReferences": child_evidence,
                    "origin": _origin(child_evidence),
                    "evidenceStatus": (
                        "PARTIAL_EVIDENCE" if child_partial or child["evidenceStatus"] == "PARTIALLY_EVIDENCED"
                        else "IMPLEMENTATION_EVIDENCED" if child_implemented
                        else "NOT_IMPLEMENTATION_VERIFIED"
                    ),
                    "implementationVerified": child_implemented,
                    "implementationVerification": (
                        "PARTIAL" if child_partial
                        else "YES" if child_implemented else "NO"
                    ),
                    "reviewRequired": True,
                    "children": [],
                }
                parent["children"].append(child_record)
                requirements.append(child_record)
            requirements.insert(len(requirements) - len(parent["children"]), parent)

    parents = [item for item in requirements if item["requirementLevel"] == "PARENT"]
    children = [item for item in requirements if item["requirementLevel"] == "CHILD"]
    files_analyzed = (
        result.analysisScope.analyzedCodeFiles
        + result.analysisScope.analyzedSupportingArtifacts
    )
    traceability = []
    for requirement in requirements:
        for evidence in requirement["evidenceReferences"]:
            traceability.append({
                "requirementId": requirement["requirementId"],
                "sourceName": evidence["sourceName"],
                "sourceFile": evidence["sourceFile"],
                "sourceClass": evidence["sourceClass"],
                "sourceMethod": evidence["sourceMethod"],
                "sourceSymbol": evidence["sourceSymbol"],
                "sourceBranch": evidence["sourceBranch"],
                "startLine": evidence["startLine"],
                "endLine": evidence["endLine"],
            })
    if not source_code_supplied:
        implementation_status = "NO"
    elif requirements and all(item["implementationVerified"] for item in requirements):
        implementation_status = "YES"
    elif any(
        item["implementationVerified"] or item["implementationVerification"] == "PARTIAL"
        for item in requirements
    ):
        implementation_status = "PARTIAL"
    else:
        implementation_status = "NO"
    class_coverage = []
    if source_code_supplied:
        for item in result.classCoverage:
            class_file = item.sourceFile
            linked_requirements = [
                requirement["requirementId"]
                for requirement in requirements
                if any(
                    evidence.get("sourceFile") == class_file
                    for evidence in requirement["evidenceReferences"]
                )
            ]
            class_coverage.append({
                "className": item.className,
                "sourceFile": class_file,
                "analysisStatus": item.analysisStatus,
                "parentRequirements": list(dict.fromkeys(
                    requirement_id for requirement_id in linked_requirements
                    if "." not in requirement_id
                )),
                "childRequirements": list(dict.fromkeys(
                    requirement_id for requirement_id in linked_requirements
                    if "." in requirement_id
                )),
                "methodsDiscovered": item.methodsDiscovered,
                "methodsAnalyzed": item.methodsAnalyzed,
                "branchesDiscovered": item.branchesDiscovered,
                "branchesAnalyzed": item.branchesAnalyzed,
                "notes": item.notes,
                "evidenceReferences": _sources(item.model_dump()),
            })
    classes_discovered = len(class_coverage) if class_coverage else None
    classes_analyzed = (
        sum(
            item["analysisStatus"] in {"ANALYZED", "PASSIVE_DATA_STRUCTURE"}
            for item in class_coverage
        )
        if class_coverage else None
    )
    coverage_gaps = [
        *result.analysisScope.limitations,
        *result.limitations,
        *result.warnings,
    ]
    return {
        "schemaVersion": "2.0",
        "project": {
            "projectName": result.documentInformation.targetApplication,
            "analysisMode": mode,
            "status": "Draft for Human Validation",
            "sourceCodeSupplied": source_code_supplied,
            "supportingEvidenceSupplied": supporting_supplied,
            "implementationVerified": implementation_status,
        },
        "analysisSummary": {
            "filesDiscovered": (
                len(result.codebaseInventory) + len(result.supportingArtifactInventory)
            ),
            "filesAnalyzed": files_analyzed,
            "filesExcluded": len(result.analysisScope.excludedFiles),
            "classesDiscovered": classes_discovered,
            "classesAnalyzed": classes_analyzed,
            "parentRequirements": len(parents),
            "childRequirements": len(children),
            "totalRequirements": len(requirements),
        },
        "requirements": requirements,
        "classCoverage": class_coverage,
        "traceability": traceability,
        "coverageGaps": list(dict.fromkeys(coverage_gaps)),
        "excludedArtifacts": result.analysisScope.excludedFiles,
    }


def _origin(evidence: list[dict]) -> str:
    types = {item["evidenceType"] for item in evidence}
    if types == {"CODE"}:
        return "CODE"
    if types == {"SUPPORTING_ARTIFACT"}:
        return "SUPPORTING_ARTIFACT"
    return "COMBINED"


def _safe_excel(value):
    if value is None:
        return ""
    text = str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def _configured_qtest_columns() -> tuple[str, ...]:
    raw_mapping = os.environ.get("TIP_QTEST_FIELD_MAPPING_JSON", "").strip()
    if not raw_mapping:
        return QTEST_COLUMNS
    try:
        mapping = json.loads(raw_mapping)
    except json.JSONDecodeError as error:
        raise ValueError("TIP_QTEST_FIELD_MAPPING_JSON must contain a JSON object") from error
    if not isinstance(mapping, dict) or any(
        key not in QTEST_COLUMNS or not isinstance(value, str) or not value.strip()
        for key, value in mapping.items()
    ):
        raise ValueError(
            "TIP_QTEST_FIELD_MAPPING_JSON must map known qTest column names to non-empty labels"
        )
    columns = tuple(mapping.get(column, column) for column in QTEST_COLUMNS)
    if len(set(columns)) != len(columns):
        raise ValueError("Configured qTest column labels must be unique")
    return columns


def _configured_qtest_defaults() -> dict[str, str]:
    raw_defaults = os.environ.get("TIP_QTEST_DEFAULT_VALUES_JSON", "").strip()
    if not raw_defaults:
        return {}
    try:
        defaults = json.loads(raw_defaults)
    except json.JSONDecodeError as error:
        raise ValueError("TIP_QTEST_DEFAULT_VALUES_JSON must contain a JSON object") from error
    configurable = {"Target Release/Build", "Assigned To", "Sprint"}
    if not isinstance(defaults, dict) or any(
        key not in configurable or not isinstance(value, str)
        for key, value in defaults.items()
    ):
        raise ValueError(
            "TIP_QTEST_DEFAULT_VALUES_JSON may set Target Release/Build, Assigned To, and Sprint"
        )
    return defaults


def _plain_description(requirement: dict) -> str:
    sections = ["Requirement:", strip_html(requirement["description"])]
    criteria = requirement.get("acceptanceCriteria") or []
    if criteria:
        sections.extend(["", "Acceptance Criteria:"])
        sections.extend(f"- {strip_html(item)}" for item in criteria)
    return "\n".join(sections)


def _qtest_priority(value, requirement_id: str) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return ""
    allowed = {
        "must have": "Must have",
        "should have": "Should have",
        "nice to have": "Nice to Have",
        "low": "Low",
        "medium": "Medium",
        "high": "High",
    }
    if isinstance(value, str):
        normalized = " ".join(value.split()).casefold()
        if normalized in allowed:
            return allowed[normalized]
    raise ValueError(
        f"qTest priority for {requirement_id} is not supported: {value!r}. "
        "Use Must have, Should have, Nice to Have, Low, Medium, or High, or leave priority unspecified; "
        "TIP will not guess a mapping."
    )


def create_qtest_workbook(canonical: dict) -> bytes:
    canonical = sanitize_analysis_text(canonical)
    columns = _configured_qtest_columns()
    defaults = _configured_qtest_defaults()
    time_zone = os.environ.get("TIP_TIME_ZONE", "UTC")
    try:
        exported_at = datetime.now(ZoneInfo(time_zone)).isoformat()
    except ZoneInfoNotFoundError as error:
        raise ValueError(f"Unknown TIP_TIME_ZONE: {time_zone}") from error
    workbook = Workbook()
    cover = workbook.active
    cover.title = "Cover Page"
    project = canonical["project"]
    application_pending = project["projectName"] == APPLICATION_PENDING
    metadata = [
        ("Project Name", project["projectName"]),
        ("Exported On", exported_at),
        ("Generated By", "TIP"),
        ("Powered By", "Test Intelligence Platform"),
        ("Time Zone", time_zone),
        ("Status", "Draft for Human Validation"),
        ("Analysis Mode", project["analysisMode"]),
    ]
    for row in metadata:
        cover.append([_safe_excel(value) for value in row])
    cover.column_dimensions["A"].width = 28
    cover.column_dimensions["B"].width = 64
    for cell in cover["A"]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1D4ED8")

    sheet = workbook.create_sheet("Requirements")
    sheet.append(columns)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1D4ED8")
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for requirement in canonical["requirements"]:
        requirement_type = requirement["type"]
        if requirement_type not in {"FUNCTIONAL", "NON_FUNCTIONAL"}:
            raise ValueError(
                f"Unsupported qTest requirement type for {requirement['requirementId']}: "
                f"{requirement_type!r}."
            )
        evidence = requirement.get("evidenceReferences") or []
        source_reference = "; ".join(dict.fromkeys(
            item.get("sourceFile") or item["sourceName"] for item in evidence
        ))
        values = {
            "Id": "",
            "Name": requirement["name"],
            "Attachments": "",
            "Status": "New",
            "Type": (
                "Functional" if requirement_type == "FUNCTIONAL"
                else "Non-functional"
            ),
            "Description": _plain_description(requirement),
            "Priority": _qtest_priority(requirement.get("priority"), requirement["requirementId"]),
            "Target Release/Build": defaults.get("Target Release/Build", ""),
            "Assigned To": defaults.get("Assigned To", ""),
            "Application": project["projectName"],
            "Requirement ID": requirement["requirementId"],
            "Testable": "Yes" if requirement["testable"] else "No",
            "Project Details": requirement.get("module") or "",
            "Sprint": defaults.get("Sprint", ""),
            "Vera Id": "",
            "Vera Approval Status": "",
            "Vera Pending Tasks": "",
            "Vera Revision": "",
            "Vera Approval Route": "",
            "Vera Rejection Reason": "",
            "Parent Requirement ID": requirement.get("parentRequirementId") or "",
            "Requirement Level": requirement["requirementLevel"].title(),
            "Evidence Status": requirement["evidenceStatus"],
            "Source Reference": source_reference,
            "Implementation Verified": requirement["implementationVerification"],
            "Review Required": "Yes",
        }
        sheet.append([_safe_excel(values[column]) for column in QTEST_COLUMNS])
    if application_pending:
        application_column = QTEST_COLUMNS.index("Application") + 1
        for row in range(1, sheet.max_row + 1):
            cell = sheet.cell(row=row, column=application_column)
            cell.fill = PatternFill("solid", fgColor="C00000")
            cell.font = Font(bold=row == 1, color="FFFFFF")
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column, width in {
        "A": 16, "B": 36, "D": 28, "F": 72, "J": 28, "K": 20,
        "M": 28, "U": 22, "V": 18, "W": 28, "X": 48,
    }.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def _format_report_table(table, widths: tuple[float, ...], *, header: bool = True):
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for column, width in zip(table.columns, widths):
        column.width = Inches(width)
    for row_index, row in enumerate(table.rows):
        if header and row_index == 0:
            row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            properties = cell._tc.get_or_add_tcPr()
            margins = OxmlElement("w:tcMar")
            for side in ("top", "left", "bottom", "right"):
                margin = OxmlElement(f"w:{side}")
                margin.set(qn("w:w"), "90")
                margin.set(qn("w:type"), "dxa")
                margins.append(margin)
            properties.append(margins)
            for no_wrap in properties.findall(qn("w:noWrap")):
                properties.remove(no_wrap)
            if header and row_index == 0:
                shading = OxmlElement("w:shd")
                shading.set(qn("w:fill"), "E8EEF2")
                properties.append(shading)
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(3)
                paragraph.paragraph_format.line_spacing = 1.05
                paragraph.paragraph_format.keep_with_next = header and row_index == 0
                for run in paragraph.runs:
                    run.font.size = Pt(9)
                    run.bold = header and row_index == 0


def _add_report_diagram(document, image: bytes):
    section = document.sections[-1]
    metadata = Image.from_blob(image)
    available_width = section.page_width - section.left_margin - section.right_margin
    available_height = section.page_height - section.top_margin - section.bottom_margin - Inches(1.6)
    scale = min(available_width / metadata.px_width, available_height / metadata.px_height)
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_after = Pt(12)
    paragraph.add_run().add_picture(
        io.BytesIO(image),
        width=round(metadata.px_width * scale),
        height=round(metadata.px_height * scale),
    )


def create_final_document(
    result: AnalysisResult, canonical: dict, rendered_diagrams: dict[str, bytes],
) -> bytes:
    result = AnalysisResult.model_validate(sanitize_analysis_text(result.model_dump()))
    canonical = sanitize_analysis_text(canonical)
    document = Document()
    section = document.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.75)
    section.left_margin = section.right_margin = Inches(0.75)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.1
    for name in ("Title", "Heading 1", "Heading 2"):
        document.styles[name].font.color.rgb = RGBColor.from_string("243C46")
    project = canonical["project"]
    summary = canonical["analysisSummary"]
    document.add_heading("TIP Evidence-Derived Requirements", 0)
    document.add_paragraph(project["projectName"])
    document.add_paragraph("Draft for Human Validation · Fiserv Internal Use Only")
    document.add_heading("1. Executive Summary", 1)
    document.add_paragraph(result.executiveSummary)
    document.add_paragraph(
        f"Analyzed {summary['filesAnalyzed']:,} files. "
        f"Generated {summary['parentRequirements']:,} parent and "
        f"{summary['childRequirements']:,} child requirements."
    )
    if not project["sourceCodeSupplied"]:
        document.add_paragraph(
            "Implementation verification was not performed because source code was not supplied."
        )

    document.add_heading("2. Analysis Scope", 1)
    scope_rows = [
        ("Project", project["projectName"]),
        ("Analysis mode", project["analysisMode"]),
        ("Source code supplied", "Yes" if project["sourceCodeSupplied"] else "No"),
        ("Supporting evidence supplied", "Yes" if project["supportingEvidenceSupplied"] else "No"),
        ("Implementation verified", project["implementationVerified"]),
        ("Status", "Draft for Human Validation"),
        ("Files analyzed", str(summary["filesAnalyzed"])),
        ("Files excluded", str(summary["filesExcluded"])),
        (
            "Classes analyzed",
            str(summary["classesAnalyzed"])
            if summary["classesAnalyzed"] is not None
            else "Not available; no class count is claimed"
            if project["sourceCodeSupplied"] else "Not applicable",
        ),
    ]
    table = document.add_table(rows=0, cols=2)
    table.style = "Table Grid"
    for label, value in scope_rows:
        cells = table.add_row().cells
        cells[0].text = label
        cells[1].text = value
    _format_report_table(table, (2.1, 4.9), header=False)

    document.add_heading("3. Business Capability Summary", 1)
    if result.applicationOverview.purpose:
        document.add_paragraph(result.applicationOverview.purpose)
    else:
        document.add_paragraph("An application-level purpose was not established from the supplied evidence.")

    document.add_heading("4. Parent and Child Requirements", 1)
    document.add_paragraph(
        "Evidence is limited to the supplied artifacts. Source references follow in section 6."
        if project["sourceCodeSupplied"] else
        "These requirements describe supporting evidence; implementation was not verified because code was not supplied."
    )
    for requirement in canonical["requirements"]:
        level = requirement["requirementLevel"].title()
        document.add_heading(
            f"{requirement['requirementId']}: {requirement['name']}", 2,
        )
        evidence_label = {
            "IMPLEMENTATION_EVIDENCED": "Implementation evidenced",
            "PARTIAL_EVIDENCE": "Partial evidence",
            "NOT_IMPLEMENTATION_VERIFIED": "Implementation not verified",
        }.get(requirement["evidenceStatus"], requirement["evidenceStatus"])
        document.add_paragraph(f"{level} requirement | Evidence: {evidence_label}")
        document.add_paragraph(requirement["description"])
        if requirement["acceptanceCriteria"]:
            document.add_paragraph("Acceptance criteria")
            for criterion in requirement["acceptanceCriteria"]:
                document.add_paragraph(criterion, style="List Bullet")

    if project["sourceCodeSupplied"]:
        document.add_heading("5. Code Coverage", 1)
        if not canonical["classCoverage"]:
            document.add_paragraph(
                "Class-level coverage was not returned. No class counts or coverage percentage are claimed."
            )
        else:
            table = document.add_table(rows=1, cols=4)
            table.style = "Table Grid"
            for cell, label in zip(table.rows[0].cells, (
                "Class / source", "Analysis coverage", "Requirements", "Notes",
            )):
                cell.text = label
            for entry in canonical["classCoverage"]:
                row = table.add_row().cells
                values = (
                    f"{entry['className']} ({entry['sourceFile']})",
                    entry["analysisStatus"] + "\nMethods: " + (
                        f"{len(entry['methodsAnalyzed'])}/{len(entry['methodsDiscovered'])}"
                        if entry["methodsDiscovered"] else "N/A"
                    ) + "\nBranches: " + (
                        f"{len(entry['branchesAnalyzed'])}/{len(entry['branchesDiscovered'])}"
                        if entry["branchesDiscovered"] else "N/A"
                    ),
                    "Parents: " + (", ".join(entry["parentRequirements"]) or "None")
                    + "\nChildren: " + (", ".join(entry["childRequirements"]) or "None"),
                    entry["notes"],
                )
                for cell, value in zip(row, values):
                    cell.text = value
            _format_report_table(table, (1.75, 1.4, 1.4, 2.45))

    document.add_heading("6. Traceability", 1)
    trace_table = document.add_table(rows=1, cols=4)
    trace_table.style = "Table Grid"
    for cell, label in zip(trace_table.rows[0].cells, (
        "Requirement", "Evidence source", "Class / method / section", "Line / page",
    )):
        cell.text = label
    for item in canonical["traceability"]:
        row = trace_table.add_row().cells
        row[0].text = item["requirementId"]
        row[1].text = item["sourceFile"] or item["sourceName"]
        row[2].text = " / ".join(
            part for part in (
                item["sourceClass"], item["sourceMethod"], item["sourceSymbol"],
            ) if part
        )
        row[3].text = (
            f"{item['startLine']}-{item['endLine'] or item['startLine']}"
            if item["startLine"] else ""
        )
    _format_report_table(trace_table, (1.0, 2.5, 2.5, 1.0))

    document.add_heading("7. Gaps and Review Items", 1)
    if canonical["coverageGaps"]:
        for gap in canonical["coverageGaps"]:
            document.add_paragraph(str(gap), style="List Bullet")
    else:
        document.add_paragraph("No additional gaps were recorded. Human validation is still required.")

    diagrams = [
        (reference, diagram)
        for reference, diagram in result.umlDiagrams.entries()
        if diagram.generated
    ]
    if diagrams:
        for diagram_index, (reference, diagram) in enumerate(diagrams):
            image = rendered_diagrams.get(reference)
            metadata = Image.from_blob(image) if image else None
            section = document.add_section(WD_SECTION.NEW_PAGE)
            landscape = metadata is not None and metadata.px_width > metadata.px_height * 1.4
            section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
            section.page_width = Inches(11 if landscape else 8.5)
            section.page_height = Inches(8.5 if landscape else 11)
            if diagram_index == 0:
                document.add_heading("8. Evidence-Supported UML", 1)
            document.add_heading(diagram.title, 2)
            document.add_paragraph(diagram.description)
            if image:
                _add_report_diagram(document, image)
        section = document.add_section(WD_SECTION.NEW_PAGE)
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width = Inches(8.5)
        section.page_height = Inches(11)

    document.add_heading("Human Validation", 1)
    document.add_paragraph(
        "All requirements and diagrams are drafts for human review. Confirm business intent, "
        "evidence, acceptance criteria, traceability, and qTest mappings before approval."
    )
    document.add_paragraph(result.validationStatement)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def canonical_json_bytes(canonical: dict) -> bytes:
    return json.dumps(sanitize_analysis_text(canonical), ensure_ascii=False, indent=2).encode("utf-8")

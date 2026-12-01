import csv
import io
import json
import zipfile
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pydantic import ValidationError

from app.core.domain_errors import FeatureDeferredError, InputLimitError
from app.schemas.test_case import ImportIssue, TestCaseContent, TestCaseImport
from app.services.file_security import PatternSecretRedactor, normalize_path


def redact_test_case(content: TestCaseContent) -> TestCaseContent:
    redactor = PatternSecretRedactor()

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return redactor.redact(value).text
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        return value

    return TestCaseContent.model_validate(clean(content.model_dump(mode="json")))


def parse_csv(content: bytes, max_rows: int = 2000) -> TestCaseImport:
    if len(content) > 5 * 1024 * 1024 or b"\x00" in content:
        raise InputLimitError()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return TestCaseImport(
            records=[],
            issues=[ImportIssue(row=0, code="INVALID_ENCODING", message="Use UTF-8 CSV input.")],
        )
    reader = csv.DictReader(io.StringIO(text, newline=""))
    allowed = {*TestCaseContent.model_fields, "expected_results"}
    if (
        not reader.fieldnames
        or len(set(reader.fieldnames)) != len(reader.fieldnames)
        or not {"title", "steps"}.issubset(reader.fieldnames)
        or not set(reader.fieldnames).issubset(allowed)
    ):
        return TestCaseImport(
            records=[],
            issues=[
                ImportIssue(
                    row=1,
                    code="INVALID_HEADERS",
                    message="Use unique supported columns including title and steps.",
                )
            ],
        )
    records, issues = [], []
    try:
        for number, row in enumerate(reader, 2):
            if number > max_rows + 1:
                raise InputLimitError()
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError()
                values: dict[str, Any] = {key: value for key, value in row.items() if value != ""}
                steps = values.pop("steps", "")
                expected = values.pop("expected_results", "")
                if steps.lstrip().startswith("["):
                    values["steps"] = json.loads(steps)
                else:
                    actions = steps.splitlines()
                    outcomes = expected.splitlines()
                    if len(actions) != len(outcomes) or not actions:
                        raise ValueError()
                    values["steps"] = [
                        {"action": action, "expected_result": outcome}
                        for action, outcome in zip(actions, outcomes, strict=True)
                    ]
                for field in ("preconditions", "requirement_references"):
                    if field in values:
                        values[field] = json.loads(values[field])
                for field in ("priority", "automation_status", "status", "source_system"):
                    if field in values:
                        values[field] = values[field].upper()
                values["source_system"] = values.get("source_system", "CSV")
                records.append(redact_test_case(TestCaseContent.model_validate(values)))
            except (ValueError, TypeError, ValidationError):
                issues.append(
                    ImportIssue(
                        row=number,
                        code="INVALID_TEST_CASE",
                        message=(
                            "The row does not match the test-case schema or step/result counts."
                        ),
                    )
                )
    except csv.Error:
        issues.append(
            ImportIssue(
                row=reader.line_num,
                code="INVALID_CSV",
                message="The CSV structure could not be parsed safely.",
            )
        )
    return TestCaseImport(records=records, issues=issues)


def parse_excel(content: bytes, max_rows: int = 2000) -> TestCaseImport:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise FeatureDeferredError() from None
    if len(content) > 5 * 1024 * 1024:
        raise InputLimitError()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(entry.file_size for entry in entries) > 20 * 1024 * 1024:
                raise InputLimitError()
            if len({entry.filename.casefold() for entry in entries}) != len(entries):
                raise ValueError()
            for entry in entries:
                if entry.is_dir():
                    continue
                normalize_path(entry.filename)
                if (
                    entry.flag_bits & 1
                    or entry.file_size / max(1, entry.compress_size) > 100
                    or "vbaproject" in entry.filename.casefold()
                    or "externallinks/" in entry.filename.casefold()
                ):
                    raise ValueError()
                if entry.filename.lower().endswith((".xml", ".rels")):
                    fromstring(
                        archive.read(entry),
                        forbid_dtd=True,
                        forbid_entities=True,
                        forbid_external=True,
                    )
        workbook = load_workbook(
            io.BytesIO(content), read_only=True, data_only=False, keep_links=False
        )
        try:
            if len(workbook.worksheets) != 1:
                raise ValueError()
            sheet = workbook.worksheets[0]
            if sheet.max_column is not None and sheet.max_column > 30:
                raise ValueError()
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            for number, row in enumerate(sheet.iter_rows(max_row=max_rows + 2, max_col=30), 1):
                if number > max_rows + 1 and any(cell.value is not None for cell in row):
                    raise InputLimitError()
                if any(cell.data_type == "f" for cell in row):
                    raise ValueError()
                values = [str(cell.value) if cell.value is not None else "" for cell in row]
                while values and values[-1] == "":
                    values.pop()
                if values:
                    writer.writerow(values)
            parsed = parse_csv(output.getvalue().encode("utf-8"), max_rows)
            return TestCaseImport(
                records=[
                    record.model_copy(update={"source_system": "EXCEL"})
                    for record in parsed.records
                ],
                issues=parsed.issues,
            )
        finally:
            workbook.close()
    except (ValueError, KeyError, OSError, zipfile.BadZipFile, DefusedXmlException, ParseError):
        return TestCaseImport(
            records=[],
            issues=[
                ImportIssue(
                    row=0,
                    code="INVALID_XLSX",
                    message=(
                        "Use a single-sheet, formula-free XLSX without macros or external links."
                    ),
                )
            ],
        )

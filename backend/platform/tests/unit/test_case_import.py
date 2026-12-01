import csv
import io
import json
import zipfile

from app.integrations.test_management.qtest import QTestProvider
from app.integrations.test_management.tosca import ToscaProvider
from app.services.test_case_import import parse_csv, parse_excel


def test_csv_import_normalizes_steps_and_reports_bad_rows() -> None:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=["title", "objective", "steps", "priority"])
    writer.writeheader()
    writer.writerow(
        {
            "title": "Account lookup",
            "objective": "Retrieve account details.",
            "steps": json.dumps(
                [{"action": "Request account", "expected_result": "Account returned"}]
            ),
            "priority": "high",
        }
    )
    writer.writerow({"title": "", "steps": "not valid"})
    result = parse_csv(stream.getvalue().encode())
    assert len(result.records) == 1 and len(result.issues) == 1
    assert result.records[0].steps[0].expected_result == "Account returned"
    assert result.records[0].source_system == "CSV"
    assert result.issues[0].row == 3


def test_csv_headers_and_plain_multiline_steps_are_validated() -> None:
    assert parse_csv(b"title,title\none,two\n").issues[0].code == "INVALID_HEADERS"
    result = parse_csv(b"title,steps,expected_results\nLookup,Request account,Account returned\n")
    assert len(result.records) == 1
    assert parse_csv(b"title,steps\nTitle,Missing expected result\n").issues


async def test_test_management_stubs_never_claim_live_connectivity() -> None:
    for provider in (QTestProvider(), ToscaProvider()):
        status = await provider.health()
        assert status.mode == "mock" and not status.connected
        assert "Test API linked" in status.message


def test_optional_excel_import_and_formula_rejection() -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["title", "steps", "expected_results"])
    sheet.append(["Account lookup", "Request account", "Account returned"])
    stream = io.BytesIO()
    workbook.save(stream)
    parsed = parse_excel(stream.getvalue())
    assert len(parsed.records) == 1 and parsed.records[0].source_system == "EXCEL"
    sheet["A2"] = "=1+1"
    stream = io.BytesIO()
    workbook.save(stream)
    rejected = parse_excel(stream.getvalue())
    assert not rejected.records and rejected.issues[0].code == "INVALID_XLSX"
    workbook.close()


def test_malformed_excel_xml_is_reported_without_parser_details() -> None:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<malformed")
    result = parse_excel(stream.getvalue())
    assert not result.records and result.issues[0].code == "INVALID_XLSX"
    assert "malformed" not in result.issues[0].message

import csv
import io
import json
from typing import Any, Protocol


class ExportProvider(Protocol):
    media_type: str

    def render(self, metadata: dict[str, Any], records: list[dict[str, Any]]) -> str: ...


class JSONExportProvider:
    media_type = "application/json"

    def render(self, metadata: dict[str, Any], records: list[dict[str, Any]]) -> str:
        return json.dumps({"metadata": metadata, "data": records}, ensure_ascii=True, indent=2)


def safe_csv_cell(value: object) -> str:
    text = (
        json.dumps(value, ensure_ascii=True, sort_keys=True)
        if isinstance(value, (dict, list))
        else ""
        if value is None
        else str(value)
    )
    return (
        "'" + text
        if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@"))
        or text.startswith(("\t", "\r", "\n"))
        else text
    )


class CSVExportProvider:
    media_type = "text/csv"

    def render(self, metadata: dict[str, Any], records: list[dict[str, Any]]) -> str:
        meta_columns = {
            "export_project_id": metadata["project_id"],
            "export_project_name": metadata["project_name"],
            "export_timestamp": metadata["exported_at"],
            "export_filters": metadata["filters"],
            "coverage_version": metadata["coverage_version"],
        }
        fields = [
            *meta_columns,
            *sorted({key for row in records for key in row} - set(meta_columns)),
        ]
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        for record in records or [{}]:
            writer.writerow(
                {key: safe_csv_cell(value) for key, value in {**record, **meta_columns}.items()}
            )
        return output.getvalue()

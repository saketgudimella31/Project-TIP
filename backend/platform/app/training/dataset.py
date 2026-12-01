import json
from typing import Any


class CuratedDatasetValidator:
    def validate(self, records: list[dict[str, Any]]) -> list[str]:
        errors = []
        if not records:
            errors.append("EMPTY_DATASET")
        for record in records:
            if (
                not record.get("reviewer_approved")
                or record.get("data_quality_status") != "APPROVED"
                or record.get("redaction_status") != "REVIEWED"
                or not record.get("reviewer_id")
            ):
                errors.append("UNAPPROVED_RECORD")
            if not record.get("dataset_version") or not record.get("source_id"):
                errors.append("MISSING_PROVENANCE")
        return sorted(set(errors))


class JSONLDatasetExportProvider:
    def render(self, dataset_version: str, records: list[dict[str, Any]]) -> str:
        if CuratedDatasetValidator().validate(records) or any(
            record["dataset_version"] != dataset_version for record in records
        ):
            raise ValueError("Only approved records from one dataset version may be exported.")
        return "".join(
            json.dumps(
                {
                    "dataset_version": dataset_version,
                    "record_id": record["id"],
                    "source_reference": {
                        "kind": record["source_kind"],
                        "id": record["source_id"],
                        "version": record["source_version"],
                    },
                    "input_evidence": record["input_evidence"],
                    "original_output": record["original_output"],
                    "corrected_output": record["corrected_output"],
                    "reviewer_id": record["reviewer_id"],
                    "reviewed_at": record["reviewed_at"],
                    "data_quality_status": record["data_quality_status"],
                    "redaction_status": record["redaction_status"],
                },
                ensure_ascii=True,
            )
            + "\n"
            for record in records
        )

import csv
import io
import json

from fastapi import FastAPI
from httpx import AsyncClient


async def test_manual_test_cases_versions_filters_and_csv_import(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "Test cases"})
    ).json()["data"]["id"]
    payload = {
        "title": "Account lookup",
        "objective": "Retrieve account details.",
        "steps": [{"action": "Request account", "expected_result": "Account returned"}],
        "module": "accounts",
    }
    created = await project_client.post(f"/api/v1/projects/{project_id}/test-cases", json=payload)
    assert created.status_code == 201, created.text
    identity = created.json()["data"]["id"]
    changed = await project_client.patch(
        f"/api/v1/test-cases/{identity}",
        json={"expected_version": 1, "content": {**payload, "automation_status": "AUTOMATED"}},
    )
    assert changed.status_code == 200 and changed.json()["data"]["version"] == 2
    stale = await project_client.patch(
        f"/api/v1/test-cases/{identity}", json={"expected_version": 1, "content": payload}
    )
    assert stale.status_code == 409
    filtered = await project_client.get(
        f"/api/v1/projects/{project_id}/test-cases?automation_status=AUTOMATED"
    )
    assert filtered.json()["pagination"]["total_items"] == 1
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=["title", "steps", "external_id"])
    writer.writeheader()
    writer.writerow(
        {"title": "Imported case", "steps": json.dumps(payload["steps"]), "external_id": "CSV-1"}
    )
    writer.writerow({"title": "Invalid", "steps": "missing outcome", "external_id": "CSV-2"})
    imported = await project_client.post(
        f"/api/v1/projects/{project_id}/test-cases/import",
        files={"file": ("cases.csv", stream.getvalue().encode(), "text/csv")},
    )
    assert imported.status_code == 202, imported.text
    await project_application.state.job_runner.drain()
    report = await project_client.get(
        "/api/v1/test-case-imports/" + imported.json()["data"]["run_id"]
    )
    assert report.json()["data"]["created"] == 1
    assert report.json()["data"]["rejected"] == 1
    job = await project_client.get("/api/v1/jobs/" + imported.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "PARTIALLY_SUCCEEDED"
    for provider in ("qtest", "tosca"):
        result = await project_client.post(
            f"/api/v1/integrations/test-management/{provider}/test-connection"
        )
        assert result.json()["data"]["mode"] == "mock" and not result.json()["data"]["connected"]

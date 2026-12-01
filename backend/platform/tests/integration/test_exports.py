import csv
import io

from fastapi import FastAPI
from httpx import AsyncClient


async def test_exports_include_metadata_and_neutralize_csv_formulas(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (await project_client.post("/api/v1/projects", json={"name": "Exports"})).json()[
        "data"
    ]["id"]
    await project_client.post(
        f"/api/v1/projects/{project_id}/requirements",
        json={"title": "=SUM(1,2)", "description": "Exported candidate requiring review."},
    )
    for format_name in ("JSON", "CSV"):
        queued = await project_client.post(
            f"/api/v1/projects/{project_id}/exports",
            json={"format": format_name, "resource": "requirements"},
        )
        assert queued.status_code == 202
        await project_application.state.job_runner.drain()
        identity = queued.json()["data"]["run_id"]
        status = await project_client.get(f"/api/v1/exports/{identity}")
        assert status.json()["data"]["download_available"], status.text
        assert status.json()["data"]["content_hash"]
        downloaded = await project_client.get(f"/api/v1/exports/{identity}/download")
        assert (
            downloaded.status_code == 200
            and "attachment" in downloaded.headers["Content-Disposition"]
        )
        if format_name == "JSON":
            assert downloaded.json()["metadata"]["project_id"] == project_id
            assert downloaded.json()["data"][0]["status"] == "PENDING_REVIEW"
        else:
            rows = list(csv.DictReader(io.StringIO(downloaded.text)))
            assert rows[0]["title"].startswith("'=")
            assert rows[0]["coverage_version"] == "approved-mapping-v1"
    exports = await project_client.get(f"/api/v1/projects/{project_id}/exports")
    assert exports.json()["pagination"]["total_items"] == 2

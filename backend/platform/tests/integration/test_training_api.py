import json

from fastapi import FastAPI
from httpx import AsyncClient

from app.api.dependencies import get_current_user
from app.core.constants import Role
from app.schemas.identity import Identity


async def test_training_is_explicitly_curated_approved_and_exported_without_training(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (await project_client.post("/api/v1/projects", json={"name": "Curation"})).json()[
        "data"
    ]["id"]
    prefix = f"/api/v1/projects/{project_id}"
    requirement = (
        await project_client.post(
            prefix + "/requirements",
            json={"title": "Lookup", "description": "Retrieve account details."},
        )
    ).json()["data"]
    await project_client.post(
        f"/api/v1/requirements/{requirement['id']}/review",
        json={"expected_version": 1, "action": "APPROVE"},
    )
    empty = await project_client.get(prefix + "/training-records")
    assert empty.json()["pagination"]["total_items"] == 0
    curated = await project_client.post(
        prefix + "/training-records",
        json={
            "source_kind": "REQUIREMENT",
            "source_id": requirement["id"],
            "source_version": 2,
            "dataset_version": "reviewed-v1",
            "corrected_output": {
                "description": "Retrieve account details.",
                "api_key": "secret-canary",
            },
        },
    )
    assert curated.status_code == 201, curated.text
    record = curated.json()["data"]
    assert not record["reviewer_approved"] and record["data_quality_status"] == "PENDING"
    assert "secret-canary" not in curated.text
    blocked = await project_client.post(
        f"/api/v1/training-records/{record['id']}/review",
        json={"expected_version": 1, "decision": "APPROVE"},
    )
    assert blocked.status_code == 409
    early = await project_client.post(
        prefix + "/training-datasets/export", json={"dataset_version": "reviewed-v1"}
    )
    await project_application.state.job_runner.drain()
    early_job = await project_client.get("/api/v1/jobs/" + early.json()["data"]["job"]["id"])
    assert early_job.json()["data"]["status"] == "FAILED"
    approved = await project_client.post(
        f"/api/v1/training-records/{record['id']}/review",
        json={
            "expected_version": 1,
            "decision": "APPROVE",
            "quality_confirmed": True,
            "redaction_confirmed": True,
        },
    )
    assert approved.status_code == 200 and approved.json()["data"]["reviewer_approved"]
    export = await project_client.post(
        prefix + "/training-datasets/export", json={"dataset_version": "reviewed-v1"}
    )
    await project_application.state.job_runner.drain()
    exported = await project_client.get("/api/v1/exports/" + export.json()["data"]["run_id"])
    assert exported.json()["data"]["download_available"], exported.text
    assert not exported.json()["data"]["metadata"]["training_executed"]
    download = await project_client.get(
        "/api/v1/exports/" + export.json()["data"]["run_id"] + "/download"
    )
    assert download.status_code == 200 and "ndjson" in download.headers["Content-Type"]
    line = json.loads(download.text.splitlines()[0])
    assert line["dataset_version"] == "reviewed-v1" and line["data_quality_status"] == "APPROVED"
    assert line["redaction_status"] == "REVIEWED"
    identity = Identity.model_validate((await project_client.get("/api/v1/auth/me")).json()["data"])

    async def viewer() -> Identity:
        return identity.model_copy(update={"roles": (Role.VIEWER,)})

    project_application.dependency_overrides[get_current_user] = viewer
    try:
        denied = await project_client.get(
            "/api/v1/exports/" + export.json()["data"]["run_id"] + "/download"
        )
        assert denied.status_code == 403
        assert (await project_client.get(prefix + "/training-records")).status_code == 403
    finally:
        project_application.dependency_overrides.pop(get_current_user)

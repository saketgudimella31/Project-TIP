from fastapi import FastAPI
from httpx import AsyncClient


async def test_reviewed_gap_suggestions_never_grant_coverage(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "Gap suggestions"})
    ).json()["data"]["id"]
    prefix = f"/api/v1/projects/{project_id}"
    requirement = (
        await project_client.post(
            prefix + "/requirements",
            json={
                "title": "Account lock",
                "description": "Lock the account after five failed login attempts.",
                "acceptance_criteria": ["Account is locked after the fifth failed attempt."],
            },
        )
    ).json()["data"]
    approved = await project_client.post(
        f"/api/v1/requirements/{requirement['id']}/review",
        json={"expected_version": 1, "action": "APPROVE"},
    )
    assert approved.status_code == 200
    queued = await project_client.post(
        prefix + "/coverage/gap-suggestions/generate",
        json={"requirement_id": requirement["id"], "expected_requirement_version": 2},
    )
    assert queued.status_code == 202
    await project_application.state.job_runner.drain()
    job = await project_client.get("/api/v1/jobs/" + queued.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "SUCCEEDED", job.text
    result = await project_client.get(prefix + "/coverage/gap-suggestions")
    suggestion = result.json()["data"][0]
    assert suggestion["review_status"] == "SUGGESTED" and suggestion["generation_mode"] == "mock"
    reviewed = await project_client.post(
        f"/api/v1/gap-suggestions/{suggestion['id']}/review",
        json={"expected_version": 1, "decision": "APPROVE"},
    )
    assert reviewed.json()["data"]["review_status"] == "APPROVED"
    await project_client.post(prefix + "/coverage/calculate", json={})
    await project_application.state.job_runner.drain()
    coverage = await project_client.get(prefix + "/coverage")
    assert coverage.json()["data"]["metrics"]["coverage_percentage"] == 0
    assert (await project_client.get(prefix + "/test-cases")).json()["pagination"][
        "total_items"
    ] == 0
    await project_client.patch(
        f"/api/v1/requirements/{requirement['id']}",
        json={
            "expected_version": 2,
            "content": {"title": "Account lock", "description": "Changed behavior."},
        },
    )
    stale = await project_client.get(prefix + "/coverage/gap-suggestions")
    assert stale.json()["data"][0]["review_status"] == "STALE"
    assert (
        await project_client.post(
            f"/api/v1/gap-suggestions/{suggestion['id']}/review",
            json={"expected_version": 2, "decision": "APPROVE"},
        )
    ).status_code == 409

from fastapi import FastAPI
from httpx import AsyncClient


async def test_requirement_comparison_never_merges_and_detects_stale_evidence(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "Comparison"})
    ).json()["data"]["id"]
    path = f"/api/v1/projects/{project_id}/requirements"
    for _ in range(2):
        response = await project_client.post(
            path, json={"title": "Retrieve account", "description": "Retrieve account details."}
        )
        assert response.status_code == 201
    queued = await project_client.post(path + "/compare", json={"include_jira": False})
    assert queued.status_code == 202
    await project_application.state.job_runner.drain()
    job = await project_client.get("/api/v1/jobs/" + queued.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "SUCCEEDED", job.text
    response = await project_client.get(f"/api/v1/projects/{project_id}/requirement-matches")
    matches = response.json()["data"]
    assert len(matches) == 1 and matches[0]["similarity_score"] == 1
    match = matches[0]
    assert match["review_status"] == "PENDING_REVIEW"
    reviewed = await project_client.post(
        f"/api/v1/requirement-matches/{match['id']}/review",
        json={"expected_version": 1, "decision": "CONFIRM"},
    )
    assert reviewed.status_code == 200 and reviewed.json()["data"]["review_status"] == "CONFIRMED"
    assert len((await project_client.get(path)).json()["data"]) == 2
    edited = await project_client.patch(
        f"/api/v1/requirements/{match['source_requirement_id']}",
        json={
            "expected_version": 1,
            "content": {"title": "Changed", "description": "Different requirement."},
        },
    )
    assert edited.status_code == 200
    stale = await project_client.get(
        f"/api/v1/projects/{project_id}/requirement-matches?review_status=STALE"
    )
    assert len(stale.json()["data"]) == 1
    assert stale.json()["data"][0]["review_status"] == "STALE"
    rejected = await project_client.post(
        f"/api/v1/requirement-matches/{match['id']}/review",
        json={"expected_version": 2, "decision": "CONFIRM"},
    )
    assert rejected.status_code == 409

from fastapi import FastAPI
from httpx import AsyncClient


async def test_suggested_mapping_needs_review_and_becomes_stale_after_edit(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "Traceability"})
    ).json()["data"]["id"]
    requirement = (
        await project_client.post(
            f"/api/v1/projects/{project_id}/requirements",
            json={"title": "Retrieve account", "description": "Retrieve account details."},
        )
    ).json()["data"]
    approved = await project_client.post(
        f"/api/v1/requirements/{requirement['id']}/review",
        json={"expected_version": 1, "action": "APPROVE"},
    )
    assert approved.status_code == 200
    case_payload = {
        "title": "Retrieve account",
        "objective": "Retrieve account details.",
        "requirement_references": [requirement["id"]],
        "steps": [{"action": "Request account", "expected_result": "Account details returned"}],
    }
    case = (
        await project_client.post(f"/api/v1/projects/{project_id}/test-cases", json=case_payload)
    ).json()["data"]
    generated = await project_client.post(
        f"/api/v1/projects/{project_id}/traceability/generate", json={}
    )
    assert generated.status_code == 202
    await project_application.state.job_runner.drain()
    job = await project_client.get("/api/v1/jobs/" + generated.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "SUCCEEDED", job.text
    mappings = (await project_client.get(f"/api/v1/projects/{project_id}/traceability")).json()[
        "data"
    ]
    assert len(mappings) == 1 and mappings[0]["approval_status"] == "SUGGESTED"
    mapping = mappings[0]
    rejected = await project_client.post(
        f"/api/v1/traceability/{mapping['id']}/review",
        json={"expected_version": 1, "decision": "REJECT"},
    )
    assert rejected.json()["data"]["approval_status"] == "REJECTED"
    accepted = await project_client.post(
        f"/api/v1/traceability/{mapping['id']}/review",
        json={"expected_version": 2, "decision": "APPROVE"},
    )
    assert accepted.json()["data"]["approval_status"] == "APPROVED"
    changed = await project_client.patch(
        f"/api/v1/test-cases/{case['id']}",
        json={
            "expected_version": 1,
            "content": {**case_payload, "objective": "Changed test intent."},
        },
    )
    assert changed.status_code == 200
    stale = await project_client.get(
        f"/api/v1/projects/{project_id}/traceability?approval_status=STALE"
    )
    assert len(stale.json()["data"]) == 1
    assert (
        await project_client.post(
            f"/api/v1/traceability/{mapping['id']}/review",
            json={"expected_version": 3, "decision": "APPROVE"},
        )
    ).status_code == 409

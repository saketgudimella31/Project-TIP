from fastapi import FastAPI
from httpx import AsyncClient


async def test_coverage_requires_current_human_approved_mapping(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (await project_client.post("/api/v1/projects", json={"name": "Coverage"})).json()[
        "data"
    ]["id"]
    prefix = f"/api/v1/projects/{project_id}"

    async def calculate():
        queued = await project_client.post(prefix + "/coverage/calculate", json={})
        assert queued.status_code == 202
        await project_application.state.job_runner.drain()
        job = await project_client.get("/api/v1/jobs/" + queued.json()["data"]["job"]["id"])
        assert job.json()["data"]["status"] == "SUCCEEDED", job.text
        result = await project_client.get(prefix + "/coverage")
        assert result.status_code == 200, result.text
        return result.json()["data"]["metrics"]

    assert (await calculate())["status"] == "NOT_CALCULABLE"
    requirements = []
    for title in ("Retrieve account", "Archive invoice"):
        row = (
            await project_client.post(
                prefix + "/requirements",
                json={
                    "title": title,
                    "description": title,
                    "priority": "HIGH",
                    "related_module": "accounts",
                },
            )
        ).json()["data"]
        approved = await project_client.post(
            f"/api/v1/requirements/{row['id']}/review",
            json={"expected_version": 1, "action": "APPROVE"},
        )
        requirements.append(approved.json()["data"])
    await project_client.post(
        prefix + "/requirements", json={"title": "Unapproved", "description": "Not counted"}
    )
    case_payload = {
        "title": "Account test",
        "objective": "Retrieve account",
        "requirement_references": [requirements[0]["id"]],
        "automation_status": "AUTOMATED",
        "steps": [{"action": "Request account", "expected_result": "Account returned"}],
    }
    case = (await project_client.post(prefix + "/test-cases", json=case_payload)).json()["data"]
    await project_client.post(
        prefix + "/traceability/generate", json={"requirement_ids": [requirements[0]["id"]]}
    )
    await project_application.state.job_runner.drain()
    mapping = (await project_client.get(prefix + "/traceability")).json()["data"][0]
    assert (await calculate())["coverage_percentage"] == 0
    await project_client.post(
        f"/api/v1/traceability/{mapping['id']}/review",
        json={"expected_version": 1, "decision": "REJECT"},
    )
    assert (await calculate())["coverage_percentage"] == 0
    await project_client.post(
        f"/api/v1/traceability/{mapping['id']}/review",
        json={"expected_version": 2, "decision": "APPROVE"},
    )
    metrics = await calculate()
    assert metrics["total_approved_requirements"] == 2
    assert metrics["covered_requirements"] == 1 and metrics["coverage_percentage"] == 50
    assert metrics["automation_coverage_percentage"] == 50
    uncovered = await project_client.get(prefix + "/coverage/uncovered-requirements")
    assert uncovered.json()["pagination"]["total_items"] == 1
    assert uncovered.json()["data"][0]["id"] == requirements[1]["id"]
    changed = await project_client.patch(
        f"/api/v1/test-cases/{case['id']}",
        json={"expected_version": 1, "content": {**case_payload, "objective": "Changed intent"}},
    )
    assert changed.status_code == 200
    stale = await calculate()
    assert stale["coverage_percentage"] == 0 and stale["stale_mappings"] == 1

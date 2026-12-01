from uuid import uuid4

from fastapi import FastAPI
from httpx import AsyncClient


async def test_upload_analysis_generation_and_review_workflow(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "End to end"})
    ).json()["data"]["id"]
    content = (
        b"from fastapi import FastAPI\napp = FastAPI()\n"
        b"@app.get('/accounts')\ndef accounts():\n    return []\n"
    )
    upload = await project_client.post(
        f"/api/v1/projects/{project_id}/sources/files",
        files={"files": ("main.py", content, "text/plain")},
    )
    source_id = upload.json()["data"]["source"]["id"]
    runner = project_application.state.job_runner
    await runner.drain()
    analysis = await project_client.post(
        f"/api/v1/projects/{project_id}/analysis", json={"source_ids": [source_id]}
    )
    assert analysis.status_code == 202, analysis.text
    await runner.drain()
    result = await project_client.get("/api/v1/analysis-runs/" + analysis.json()["data"]["run_id"])
    assert result.json()["data"]["status"] == "SUCCEEDED", result.text
    chunks = (
        await project_client.get(
            f"/api/v1/projects/{project_id}/source-chunks?component_type=endpoint"
        )
    ).json()["data"]
    assert chunks
    key = str(uuid4())
    payload = {"chunk_ids": [chunks[0]["id"]]}
    generated = await project_client.post(
        f"/api/v1/projects/{project_id}/requirements/generate",
        json=payload,
        headers={"Idempotency-Key": key},
    )
    assert generated.status_code == 202, generated.text
    await runner.drain()
    job = await project_client.get("/api/v1/jobs/" + generated.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "SUCCEEDED", job.text
    repeat = await project_client.post(
        f"/api/v1/projects/{project_id}/requirements/generate",
        json=payload,
        headers={"Idempotency-Key": key},
    )
    assert repeat.json()["data"]["duplicate"]
    await runner.drain()
    requirements = (await project_client.get(f"/api/v1/projects/{project_id}/requirements")).json()[
        "data"
    ]
    assert len(requirements) == 1
    candidate = requirements[0]
    assert candidate["status"] == "PENDING_REVIEW"
    assert candidate["generation_method"] == "MOCK"
    assert candidate["model_version"] and candidate["prompt_version"]
    evidence = await project_client.get(f"/api/v1/requirements/{candidate['id']}/evidence")
    assert evidence.json()["data"][0]["relative_path"] == "main.py"
    approved = await project_client.post(
        f"/api/v1/requirements/{candidate['id']}/review",
        json={"expected_version": 1, "action": "APPROVE", "comments": "Verified evidence."},
    )
    assert approved.status_code == 200 and approved.json()["data"]["status"] == "APPROVED"
    stale = await project_client.post(
        f"/api/v1/requirements/{candidate['id']}/review",
        json={"expected_version": 1, "action": "REJECT"},
    )
    assert stale.status_code == 409
    history = await project_client.get(f"/api/v1/requirements/{candidate['id']}/history")
    assert history.status_code == 200, history.text
    assert history.json()["pagination"]["total_items"] == 2
    page = await project_client.get(
        f"/api/v1/requirements/{candidate['id']}/history?page_size=1&sort_order=asc"
    )
    assert page.status_code == 200, page.text
    assert len(page.json()["data"]) == 1
    assert page.json()["pagination"]["total_items"] == 2
    regeneration = await project_client.post(
        f"/api/v1/requirements/{candidate['id']}/regenerate", json={"expected_version": 2}
    )
    assert regeneration.status_code == 202, regeneration.text
    await runner.drain()
    requirements = (await project_client.get(f"/api/v1/projects/{project_id}/requirements")).json()[
        "data"
    ]
    assert len(requirements) == 2
    assert {item["status"] for item in requirements} == {"REQUIRES_REGENERATION", "PENDING_REVIEW"}
    assert (await project_client.get("/api/v1/integrations/llm/health")).json()["data"][
        "mode"
    ] == "mock"

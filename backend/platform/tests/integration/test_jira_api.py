from uuid import uuid4

from fastapi import FastAPI
from httpx import AsyncClient

from app.integrations.jira.exceptions import JiraUnavailableError
from app.integrations.jira.mock_client import MockJiraClient
from app.schemas.jira import JiraPage, JiraSearchRequest


async def test_mock_jira_sync_is_read_only_normalized_and_repeatable(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    project_id = (await project_client.post("/api/v1/projects", json={"name": "Jira"})).json()[
        "data"
    ]["id"]
    health = await project_client.post("/api/v1/integrations/jira/test-connection")
    assert health.json()["data"]["mode"] == "mock" and not health.json()["data"]["connected"]
    projects = await project_client.get("/api/v1/integrations/jira/projects")
    assert projects.json()["data"][0]["key"] == "MOCK"
    types = await project_client.get("/api/v1/integrations/jira/projects/MOCK/issue-types")
    assert len(types.json()["data"]) == 4
    key = str(uuid4())
    path = f"/api/v1/projects/{project_id}/jira/sync"
    sync = await project_client.post(
        path, json={"project_key": "MOCK"}, headers={"Idempotency-Key": key}
    )
    assert sync.status_code == 202, sync.text
    await project_application.state.job_runner.drain()
    job = await project_client.get("/api/v1/jobs/" + sync.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "SUCCEEDED", job.text
    issues = await project_client.get(f"/api/v1/projects/{project_id}/jira/issues?page_size=2")
    assert issues.json()["pagination"]["total_items"] == 4
    assert all(item["mode"] == "mock" for item in issues.json()["data"])
    parent = await project_client.get(f"/api/v1/projects/{project_id}/jira/issues/MOCK-1")
    assert len(parent.json()["data"]["child_keys"]) == 3
    repeated = await project_client.post(
        path, json={"project_key": "MOCK"}, headers={"Idempotency-Key": key}
    )
    assert repeated.json()["data"]["duplicate"]
    rerun = await project_client.post(path, json={"project_key": "MOCK"})
    await project_application.state.job_runner.drain()
    assert rerun.status_code == 202
    versions = (await project_client.get(f"/api/v1/projects/{project_id}/jira/issues")).json()[
        "data"
    ]
    assert len(versions) == 4 and all(item["version"] == 1 for item in versions)
    runs = await project_client.get(f"/api/v1/projects/{project_id}/jira/sync-runs")
    assert runs.json()["pagination"]["total_items"] == 2
    assert not any("create-issue" in path for path in project_application.openapi()["paths"])


async def test_partial_jira_sync_retains_successful_pages_and_safe_failure(
    project_client: AsyncClient, project_application: FastAPI
) -> None:
    class InterruptedJira(MockJiraClient):
        async def search(self, query: JiraSearchRequest, token: str | None = None) -> JiraPage:
            if token is not None:
                raise JiraUnavailableError()
            return await super().search(query, token)

    project_application.state.jira_service.client = InterruptedJira()
    project_id = (
        await project_client.post("/api/v1/projects", json={"name": "Partial Jira"})
    ).json()["data"]["id"]
    response = await project_client.post(
        f"/api/v1/projects/{project_id}/jira/sync", json={"project_key": "MOCK"}
    )
    await project_application.state.job_runner.drain()
    job = await project_client.get("/api/v1/jobs/" + response.json()["data"]["job"]["id"])
    assert job.json()["data"]["status"] == "PARTIALLY_SUCCEEDED"
    issues = await project_client.get(f"/api/v1/projects/{project_id}/jira/issues")
    assert issues.json()["pagination"]["total_items"] == 2
    runs = await project_client.get(f"/api/v1/projects/{project_id}/jira/sync-runs")
    assert runs.json()["data"][0]["error_code"] == "JIRA_UNAVAILABLE"

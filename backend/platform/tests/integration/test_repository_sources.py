import base64
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import httpx
from fastapi import FastAPI

from app.application import create_app
from app.core.config import Settings

type ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[httpx.AsyncClient]]


async def test_repository_selection_flows_through_shared_ingestion(
    migrated_settings: Settings,
    client_factory: ClientFactory,
) -> None:
    blob_requests: list[str] = []
    commit, tree, blob = "a" * 40, "b" * 40, "c" * 40
    source_bytes = b'from fastapi import FastAPI\npassword = "secret-canary"\n'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/repos/team/application"):
            return httpx.Response(200, json={"default_branch": "main"})
        if "/commits/" in request.url.path:
            return httpx.Response(200, json={"sha": commit, "commit": {"tree": {"sha": tree}}})
        if "/git/trees/" in request.url.path:
            return httpx.Response(
                200,
                json={
                    "truncated": False,
                    "tree": [
                        {
                            "path": "main.py",
                            "sha": blob,
                            "mode": "100644",
                            "type": "blob",
                            "size": len(source_bytes),
                        },
                        {
                            "path": "copy.py",
                            "sha": blob,
                            "mode": "100644",
                            "type": "blob",
                            "size": len(source_bytes),
                        },
                    ],
                },
            )
        blob_requests.append(request.url.path)
        return httpx.Response(
            200,
            json={
                "content": base64.b64encode(source_bytes).decode(),
                "encoding": "base64",
                "size": len(source_bytes),
            },
        )

    settings = migrated_settings.model_copy(update={"github_enabled": True})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as upstream:
        app = create_app(settings, repository_http_client=upstream, configure_app_logging=False)
        async with client_factory(app) as client:
            payload = {
                "provider": "github",
                "url": "https://github.com/team/application",
                "reference": "main",
            }
            validated = await client.post("/api/v1/repositories/validate", json=payload)
            assert validated.status_code == 200
            assert validated.json()["data"]["resolved_commit"] == commit
            tree_response = await client.post(
                "/api/v1/repositories/tree", json={**payload, "recursive": True, "page_size": 1}
            )
            assert tree_response.json()["pagination"]["total_items"] == 2
            project = (
                await client.post("/api/v1/projects", json={"name": "Repository project"})
            ).json()["data"]["id"]
            response = await client.post(
                f"/api/v1/projects/{project}/sources/repository",
                json={**payload, "paths": ["main.py", "copy.py"]},
            )
            assert response.status_code == 202, response.text
            await app.state.job_runner.drain()
            receipt = response.json()["data"]
            job = (await client.get(f"/api/v1/jobs/{receipt['job']['id']}")).json()["data"]
            assert job["status"] == "SUCCEEDED"
            source = (
                await client.get(f"/api/v1/projects/{project}/sources/{receipt['source']['id']}")
            ).json()["data"]
            assert source["resolved_commit"] == commit
            assert source["accepted_file_count"] == 2
            assert source["duplicate_file_count"] == 1
            files = await client.get(f"/api/v1/projects/{project}/sources/{source['id']}/files")
            assert "secret-canary" not in files.text
    assert len(blob_requests) == 1


async def test_disabled_repository_routes_return_actionable_errors(
    client: httpx.AsyncClient,
) -> None:
    response = await client.post(
        "/api/v1/repositories/validate",
        json={"provider": "github", "url": "https://github.com/team/application"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "REPOSITORY_NOT_CONFIGURED"

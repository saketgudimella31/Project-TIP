from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from uuid import UUID, uuid4

from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from app.application import create_app
from app.core.config import Settings
from app.core.constants import Role
from app.db.models import AuditEvent, Project, User
from app.db.session import Database

type ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]]


async def test_project_crud_and_audits(project_client: AsyncClient, database: Database) -> None:
    request_id = str(uuid4())
    created = await project_client.post(
        "/api/v1/projects",
        json={"name": " Customer Portal ", "description": "QA scope"},
        headers={"X-Request-ID": request_id},
    )
    assert created.status_code == 201, created.text
    project = created.json()["data"]
    assert project["name"] == "Customer Portal"
    assert project["version"] == 1
    project_id = project["id"]
    assert (await project_client.get(f"/api/v1/projects/{project_id}")).status_code == 200
    updated = await project_client.patch(
        f"/api/v1/projects/{project_id}", json={"expected_version": 1, "name": "Reviewed Portal"}
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["version"] == 2
    archived = await project_client.delete(f"/api/v1/projects/{project_id}?expected_version=2")
    assert archived.status_code == 200
    assert archived.json()["data"]["archived"] is True
    assert (await project_client.get(f"/api/v1/projects/{project_id}")).status_code == 404
    assert (await project_client.get("/api/v1/projects")).json()["pagination"]["total_items"] == 0
    assert (await project_client.get("/api/v1/projects?archived=true")).json()["pagination"][
        "total_items"
    ] == 1
    async with database.session() as session:
        persisted = await session.get(Project, UUID(project_id))
        assert persisted is not None and persisted.archived
        assert await session.get(User, persisted.created_by) is not None
        audits = (await session.scalars(select(AuditEvent).order_by(AuditEvent.created_at))).all()
        assert [audit.event_type for audit in audits] == [
            "PROJECT_CREATED",
            "PROJECT_UPDATED",
            "PROJECT_ARCHIVED",
        ]
        assert audits[0].request_id == UUID(request_id)
        assert "QA scope" not in str([audit.details for audit in audits])


async def test_stale_project_updates_and_deletes_do_not_overwrite(
    project_client: AsyncClient,
) -> None:
    project = (await project_client.post("/api/v1/projects", json={"name": "Initial"})).json()[
        "data"
    ]
    path = f"/api/v1/projects/{project['id']}"
    assert (
        await project_client.patch(path, json={"expected_version": 1, "name": "First"})
    ).status_code == 200
    conflict = await project_client.patch(path, json={"expected_version": 1, "name": "Lost edit"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "PROJECT_VERSION_CONFLICT"
    assert (await project_client.delete(path + "?expected_version=1")).status_code == 409
    assert (await project_client.get(path)).json()["data"]["name"] == "First"


async def test_project_pagination_search_and_sorting(project_client: AsyncClient) -> None:
    for name in ("Beta", "Alpha", "100% verified"):
        assert (
            await project_client.post("/api/v1/projects", json={"name": name})
        ).status_code == 201
    result = (
        await project_client.get("/api/v1/projects?page_size=2&sort_by=name&sort_order=asc")
    ).json()
    assert [project["name"] for project in result["data"]] == ["100% verified", "Alpha"]
    assert result["pagination"] == {"page": 1, "page_size": 2, "total_items": 3, "total_pages": 2}
    searched = (await project_client.get("/api/v1/projects", params={"search": "%"})).json()
    assert searched["pagination"]["total_items"] == 1
    assert (await project_client.get("/api/v1/projects?page=2&page_size=2")).json()["data"][0][
        "name"
    ]


async def test_project_missing_id_and_invalid_payload_are_safe(project_client: AsyncClient) -> None:
    response = await project_client.get(f"/api/v1/projects/{uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PROJECT_NOT_FOUND"
    assert (await project_client.post("/api/v1/projects", json={"name": "  "})).status_code == 422


async def test_viewers_cannot_create_projects(
    migrated_settings: Settings, client_factory: ClientFactory
) -> None:
    settings = migrated_settings.model_copy(update={"development_user_role": Role.VIEWER})
    async with client_factory(create_app(settings, configure_app_logging=False)) as client:
        assert (await client.get("/api/v1/projects")).status_code == 200
        denied = await client.post("/api/v1/projects", json={"name": "Forbidden"})
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "PERMISSION_DENIED"

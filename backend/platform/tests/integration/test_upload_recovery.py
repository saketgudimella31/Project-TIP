import base64
from datetime import timedelta
from uuid import UUID

from fastapi import FastAPI
from httpx import AsyncClient

from app.core.source_types import SourceStatus
from app.core.time import utc_now
from app.db.models import SourceConnection
from app.db.session import Database


async def test_abandoned_chunk_upload_expires_in_long_running_worker(
    project_client: AsyncClient,
    project_application: FastAPI,
    database: Database,
) -> None:
    project_id = (await project_client.post("/api/v1/projects", json={"name": "Expiry"})).json()[
        "data"
    ]["id"]
    response = await project_client.post(
        f"/api/v1/projects/{project_id}/sources/chunks",
        json={
            "relative_path": "app.py",
            "chunk_index": 0,
            "total_chunks": 2,
            "content_base64": base64.b64encode(b"incomplete").decode(),
        },
    )
    assert response.status_code == 200
    source_id = UUID(response.json()["data"]["source"]["id"])
    async with database.transaction() as session:
        source = await session.get(SourceConnection, source_id)
        assert source is not None
        source.expires_at = utc_now() - timedelta(hours=1)
    await project_application.state.job_runner.maintenance()
    async with database.session() as session:
        source = await session.get(SourceConnection, source_id)
        assert source is not None and source.status == SourceStatus.FAILED
        assert source.issues[0]["code"] == "UPLOAD_EXPIRED"
    assert not (project_application.state.upload_storage.root / source_id.hex).exists()

from uuid import UUID, uuid4

from fastapi import FastAPI
from httpx import AsyncClient

from app.core.config import Settings
from app.core.source_types import JobStatus
from app.db.session import Database
from app.schemas.analysis import AnalysisRequest, ChunkQuery
from app.schemas.identity import Identity
from app.services.context import OperationContext
from app.services.source_analysis_service import SourceAnalysisService
from app.services.workflow_service import WorkflowExecutor


async def test_analysis_persists_line_evidence_and_bounded_previews(
    project_client: AsyncClient,
    project_application: FastAPI,
    database: Database,
    migrated_settings: Settings,
) -> None:
    project_id = UUID(
        (await project_client.post("/api/v1/projects", json={"name": "Analysis"})).json()["data"][
            "id"
        ]
    )
    content = (
        b"from fastapi import FastAPI\napp = FastAPI()\n"
        b"@app.get('/items')\ndef items():\n    return []\n"
    )
    receipt = (
        await project_client.post(
            f"/api/v1/projects/{project_id}/sources/files",
            files={"files": ("main.py", content, "text/plain")},
        )
    ).json()["data"]
    runner = project_application.state.job_runner
    await runner.drain()
    service = SourceAnalysisService(migrated_settings, database)
    runner.handlers["ANALYZE_SOURCE"] = WorkflowExecutor(database, service.execute)
    identity = Identity.model_validate((await project_client.get("/api/v1/auth/me")).json()["data"])
    payload = AnalysisRequest(source_ids=[receipt["source"]["id"]])
    queued = await service.start(
        project_id, payload, OperationContext(identity, uuid4(), uuid4()), uuid4(), runner
    )
    await runner.drain()
    result = await service.read(queued.run_id)
    assert result.status == JobStatus.SUCCEEDED
    assert result.files_processed == 1 and result.chunks_created > 0
    chunks, total = await service.list_chunks(project_id, ChunkQuery())
    assert total == len(chunks)
    assert all(chunk.project_id == project_id and chunk.file_id for chunk in chunks)
    assert any(chunk.related_endpoint == "/items" for chunk in chunks)
    assert all(len(chunk.snippet) <= 1200 for chunk in chunks)

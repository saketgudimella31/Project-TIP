from uuid import UUID, uuid4

from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.core.source_types import JobStatus
from app.db.models import BackgroundJob
from app.db.session import Database
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.identity import Identity
from app.services.context import OperationContext
from app.services.ingestion_service import IngestionService
from app.services.upload_storage import UploadStorage
from app.services.workflow_service import WorkflowExecutor
from app.workers.in_process import InProcessJobRunner


async def test_generic_workflows_use_existing_jobs_and_idempotency(
    project_client: AsyncClient, database: Database, migrated_settings: Settings
) -> None:
    project = (await project_client.post("/api/v1/projects", json={"name": "Workflow"})).json()[
        "data"
    ]
    project_id = UUID(project["id"])
    identity = Identity.model_validate((await project_client.get("/api/v1/auth/me")).json()["data"])
    context = OperationContext(identity, uuid4(), uuid4())
    key = uuid4()
    async with database.transaction() as session:
        job, duplicate = await WorkflowRepository(session).enqueue(
            project_id, "ANALYZE_SOURCE", {"source_ids": []}, context, key
        )
        assert not duplicate
    async with database.transaction() as session:
        repeated, duplicate = await WorkflowRepository(session).enqueue(
            project_id, "ANALYZE_SOURCE", {"source_ids": []}, context, key
        )
        assert duplicate and repeated.id == job.id

    async def operation(current: BackgroundJob, actor: OperationContext) -> JobStatus:
        assert current.payload["request"] == {"source_ids": []}
        assert actor.identity.id == identity.id
        return JobStatus.SUCCEEDED

    storage = UploadStorage(migrated_settings.storage_path)
    runner = InProcessJobRunner(
        migrated_settings,
        database,
        IngestionService(migrated_settings, database, storage),
        storage,
        handlers={"ANALYZE_SOURCE": WorkflowExecutor(database, operation)},
    )
    try:
        await runner.submit(job.id)
        await runner.drain()
        async with database.session() as session:
            finished = await session.scalar(select(BackgroundJob).where(BackgroundJob.id == job.id))
            assert finished is not None and finished.status == JobStatus.SUCCEEDED
            assert "Background operation" in finished.message
    finally:
        await runner.close()

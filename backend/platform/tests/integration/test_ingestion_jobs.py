from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.source_errors import JobConflictError
from app.core.source_types import JobStatus, SourceKind, SourceStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, Project, SourceConnection, SourceFile, User
from app.db.session import Database
from app.integrations.uploads.local import StagedFile
from app.repositories.job_repository import JobRepository
from app.schemas.identity import Identity
from app.services.context import OperationContext
from app.services.ingestion_service import IngestionService
from app.services.job_service import JobService
from app.services.upload_storage import UploadStorage
from app.workers.in_process import InProcessJobRunner


async def create_job(
    database: Database, storage: UploadStorage
) -> tuple[SourceConnection, BackgroundJob]:
    actor_id, source_id = uuid4(), uuid4()

    async def chunks():
        yield b'from fastapi import FastAPI\napi_key = "secret-canary"\n'

    staged = await storage.write(source_id, uuid4(), chunks(), 10000)
    async with database.transaction() as session:
        user = User(
            id=actor_id,
            identity_provider="development",
            external_subject=str(actor_id),
            display_name="Tester",
        )
        session.add(user)
        await session.flush()
        project = Project(name="Ingestion", created_by=actor_id, updated_by=actor_id)
        session.add(project)
        await session.flush()
        source = SourceConnection(
            id=source_id,
            project_id=project.id,
            kind=SourceKind.FILES,
            expires_at=utc_now() + timedelta(hours=24),
            created_by=actor_id,
            updated_by=actor_id,
            manifest=[
                StagedFile(
                    relative_path="app/main.py",
                    staged_id=staged.staged_id,
                    size_bytes=staged.size_bytes,
                    content_hash=staged.content_hash,
                ).model_dump(mode="json")
            ],
            received_file_count=1,
            received_bytes=staged.size_bytes,
        )
        session.add(source)
        await session.flush()
        identity = Identity(
            id=actor_id,
            subject=str(actor_id),
            display_name="Tester",
            roles=("TESTER",),
            authentication_mode="development",
        )
        job = await JobRepository(session).enqueue(
            source, OperationContext(identity, uuid4(), uuid4())
        )
    return source, job


async def test_job_ingests_redacted_content_and_cleans_staging(
    database: Database, migrated_settings: Settings
) -> None:
    storage = UploadStorage(migrated_settings.storage_path)
    source, job = await create_job(database, storage)
    service = IngestionService(migrated_settings, database, storage)
    runner = InProcessJobRunner(migrated_settings, database, service, storage)
    await runner.submit(job.id)
    await runner.drain()
    async with database.session() as session:
        current = await session.get(BackgroundJob, job.id)
        assert current is not None and current.status == JobStatus.SUCCEEDED
        file = await session.scalar(select(SourceFile).where(SourceFile.source_id == source.id))
        assert file is not None and "secret-canary" not in file.content
        assert current.progress == 100
    assert not (storage.root / source.id.hex).exists()
    await runner.close()


async def test_cancelled_queued_job_never_ingests(
    database: Database, migrated_settings: Settings
) -> None:
    storage = UploadStorage(migrated_settings.storage_path)
    source, job = await create_job(database, storage)
    async with database.transaction() as session:
        await JobRepository(session).cancel(job.id)
    await IngestionService(migrated_settings, database, storage).execute(job.id)
    async with database.session() as session:
        assert (
            await session.scalar(select(SourceFile.id).where(SourceFile.source_id == source.id))
            is None
        )
        current = await session.get(BackgroundJob, job.id)
        assert current is not None and current.status == JobStatus.CANCELLED
    await storage.cleanup(source.id)


async def test_restart_marks_interrupted_jobs_failed(
    database: Database, migrated_settings: Settings
) -> None:
    storage = UploadStorage(migrated_settings.storage_path)
    source, job = await create_job(database, storage)
    async with database.transaction() as session:
        assert await JobRepository(session).claim(job.id)
    runner = InProcessJobRunner(
        migrated_settings, database, IngestionService(migrated_settings, database, storage), storage
    )
    await runner.initialize()
    async with database.session() as session:
        current = await session.get(BackgroundJob, job.id)
        assert current is not None and current.status == JobStatus.FAILED
        assert current.error_code == "WORKER_INTERRUPTED"
        current_source = await session.get(SourceConnection, source.id)
        assert current_source is not None and current_source.status == SourceStatus.FAILED
    assert not (Path(migrated_settings.storage_path) / "incoming" / source.id.hex).exists()
    await runner.close()


@pytest.mark.parametrize("concurrent_action", ["claim", "progress", "finish"])
async def test_cancellation_handles_a_concurrent_worker_update(
    database: Database,
    migrated_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    concurrent_action: str,
) -> None:
    storage = UploadStorage(migrated_settings.storage_path)
    source, job = await create_job(database, storage)
    if concurrent_action != "claim":
        async with database.transaction() as session:
            assert await JobRepository(session).claim(job.id)

    original_get = JobRepository.get

    async def read_then_advance(repository: JobRepository, job_id: UUID) -> BackgroundJob:
        current = await original_get(repository, job_id)
        async with database.transaction() as worker_session:
            worker = JobRepository(worker_session)
            if concurrent_action == "claim":
                assert await worker.claim(job_id)
            elif concurrent_action == "progress":
                await worker.progress(job_id, 35)
            else:
                await worker.finish(job_id, JobStatus.SUCCEEDED)
        return current

    monkeypatch.setattr(JobRepository, "get", read_then_advance)
    runner = InProcessJobRunner(
        migrated_settings, database, IngestionService(migrated_settings, database, storage), storage
    )
    try:
        service = JobService(database, runner, storage)
        if concurrent_action == "finish":
            with pytest.raises(JobConflictError):
                await service.cancel(job.id)
        else:
            result = await service.cancel(job.id)
            assert result.status == JobStatus.RUNNING
            assert result.cancel_requested
            if concurrent_action == "progress":
                assert result.progress == 35

        async with database.session() as session:
            current = await session.get(BackgroundJob, job.id)
            assert current is not None
            assert current.status == (
                JobStatus.SUCCEEDED if concurrent_action == "finish" else JobStatus.RUNNING
            )
            assert current.cancel_requested is (concurrent_action != "finish")
    finally:
        await runner.close()
        await storage.cleanup(source.id)

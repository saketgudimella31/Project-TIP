import asyncio
import logging
from collections.abc import Mapping
from datetime import timedelta
from typing import Protocol
from uuid import UUID

from sqlalchemy import select

from app.core.config import Settings
from app.core.source_types import JobStatus, SourceStatus
from app.core.time import utc_now
from app.db.models.background_job import BackgroundJob
from app.db.models.source import SourceConnection
from app.db.session import Database
from app.repositories.job_repository import JobRepository
from app.schemas.source import FileIssue
from app.services.ingestion_service import IngestionService
from app.services.upload_storage import UploadStorage

logger = logging.getLogger("tip.jobs")


class BackgroundJobRunner(Protocol):
    async def initialize(self) -> None: ...

    async def submit(self, job_id: UUID) -> None: ...

    async def close(self) -> None: ...


class JobExecutor(Protocol):
    async def execute(self, job_id: UUID) -> None: ...


class InProcessJobRunner:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        ingestion: IngestionService,
        storage: UploadStorage,
        handlers: Mapping[str, JobExecutor] | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.ingestion = ingestion
        self.storage = storage
        self.handlers: dict[str, JobExecutor] = {"INGEST_SOURCE": ingestion, **(handlers or {})}
        self._tasks: dict[UUID, asyncio.Task[None]] = {}
        self._semaphore = asyncio.Semaphore(settings.ingestion_workers)
        self._start_lock = asyncio.Lock()
        self._initialized = False
        self._closed = False
        self._maintenance_task: asyncio.Task[None] | None = None
        self._maintenance_stop = asyncio.Event()

    async def initialize(self) -> None:
        if self._initialized:
            return
        async with self._start_lock:
            if self._initialized:
                return
            cleanup: list[UUID] = []
            async with self.database.transaction() as session:
                interrupted = (
                    await session.scalars(
                        select(BackgroundJob).where(
                            BackgroundJob.status == JobStatus.RUNNING,
                            BackgroundJob.job_type.in_(self.handlers),
                        )
                    )
                ).all()
                for job in interrupted:
                    await JobRepository(session).finish(
                        job.id, JobStatus.FAILED, "WORKER_INTERRUPTED"
                    )
                    if job.source_id:
                        cleanup.append(job.source_id)
                expired = (
                    await session.scalars(
                        select(SourceConnection).where(
                            SourceConnection.status == SourceStatus.UPLOADING,
                            SourceConnection.expires_at < utc_now(),
                        )
                    )
                ).all()
                for source in expired:
                    source.status = SourceStatus.FAILED
                    source.completed_at = utc_now()
                    source.issues = [
                        *source.issues,
                        FileIssue(
                            code="UPLOAD_EXPIRED",
                            message="The upload session expired before completion.",
                        ).model_dump(),
                    ]
                    cleanup.append(source.id)
                pending = list(
                    (
                        await session.scalars(
                            select(BackgroundJob.id)
                            .where(
                                BackgroundJob.status == JobStatus.QUEUED,
                                BackgroundJob.job_type.in_(self.handlers),
                            )
                            .order_by(BackgroundJob.created_at)
                            .limit(self.settings.job_queue_capacity)
                        )
                    ).all()
                )
            for source_id in cleanup:
                await self.storage.cleanup(source_id)
            self._initialized = True
            for job_id in pending:
                self._dispatch(job_id)
            self._maintenance_task = asyncio.create_task(
                self._maintain(), name="tip-upload-maintenance"
            )

    async def maintenance(self) -> None:
        cleanup: list[UUID] = []
        async with self.database.transaction() as session:
            sources = (
                await session.scalars(
                    select(SourceConnection).where(
                        SourceConnection.status == SourceStatus.UPLOADING,
                        SourceConnection.expires_at < utc_now(),
                    )
                )
            ).all()
            for source in sources:
                source.status = SourceStatus.FAILED
                source.completed_at = utc_now()
                source.issues = [
                    *source.issues,
                    FileIssue(
                        code="UPLOAD_EXPIRED",
                        message="The upload session expired before completion.",
                    ).model_dump(),
                ]
                cleanup.append(source.id)
            protected = set(
                (
                    await session.scalars(
                        select(SourceConnection.id).where(
                            SourceConnection.status.in_(
                                [
                                    SourceStatus.UPLOADING,
                                    SourceStatus.QUEUED,
                                    SourceStatus.PROCESSING,
                                ]
                            )
                        )
                    )
                ).all()
            )
            pending = list(
                (
                    await session.scalars(
                        select(BackgroundJob.id)
                        .where(
                            BackgroundJob.status == JobStatus.QUEUED,
                            BackgroundJob.job_type.in_(self.handlers),
                        )
                        .order_by(BackgroundJob.created_at)
                        .limit(self.settings.job_queue_capacity)
                    )
                ).all()
            )
        for source_id in cleanup:
            await self.storage.cleanup(source_id)
        await self.storage.sweep(
            protected, utc_now() - timedelta(hours=self.settings.upload_session_ttl_hours)
        )
        for job_id in pending:
            self._dispatch(job_id)

    async def _maintain(self) -> None:
        while not self._closed:
            try:
                await asyncio.wait_for(
                    self._maintenance_stop.wait(), self.settings.upload_cleanup_interval_seconds
                )
                return
            except TimeoutError:
                try:
                    await self.maintenance()
                except Exception:
                    logger.error(
                        "request_failed",
                        extra={
                            "event": "request_failed",
                            "error_code": "UPLOAD_MAINTENANCE_FAILED",
                        },
                    )

    def _dispatch(self, job_id: UUID) -> None:
        if (
            self._closed
            or job_id in self._tasks
            or len(self._tasks) >= self.settings.job_queue_capacity
        ):
            return

        async def execute() -> None:
            async with self._semaphore:
                async with self.database.session() as session:
                    job_type = await session.scalar(
                        select(BackgroundJob.job_type).where(BackgroundJob.id == job_id)
                    )
                handler = self.handlers.get(job_type or "")
                if handler is not None:
                    await handler.execute(job_id)

        task = asyncio.create_task(execute(), name=f"tip-ingestion-{job_id}")
        self._tasks[job_id] = task

        def completed(finished: asyncio.Task[None]) -> None:
            self._tasks.pop(job_id, None)
            if not finished.cancelled() and finished.exception() is not None:
                logger.error(
                    "request_failed",
                    extra={
                        "event": "request_failed",
                        "job_id": str(job_id),
                        "error_code": "JOB_WORKER_FAILURE",
                    },
                )

        task.add_done_callback(completed)

    async def submit(self, job_id: UUID) -> None:
        await self.initialize()
        self._dispatch(job_id)

    async def drain(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def close(self) -> None:
        self._closed = True
        self._maintenance_stop.set()
        if self._maintenance_task is not None:
            await self._maintenance_task
        if not self._tasks:
            return
        _, pending = await asyncio.wait(
            list(self._tasks.values()), timeout=self.settings.job_shutdown_timeout_seconds
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

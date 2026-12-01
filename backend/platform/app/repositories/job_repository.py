import hashlib
from uuid import UUID, uuid5

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.source_errors import JobConflictError, JobNotFoundError
from app.core.source_types import JobStatus, SourceStatus
from app.core.time import utc_now
from app.db.models.audit_event import AuditEvent
from app.db.models.background_job import BackgroundJob
from app.db.models.project import Project
from app.db.models.source import SourceConnection
from app.services.context import OperationContext

TERMINAL_JOB_STATUSES = frozenset(
    {JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.PARTIALLY_SUCCEEDED, JobStatus.CANCELLED}
)


def ingestion_job_id(source_id: UUID) -> UUID:
    return uuid5(source_id, "INGEST_SOURCE")


class JobRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, job_id: UUID) -> BackgroundJob:
        job = await self.session.scalar(
            select(BackgroundJob)
            .join(Project, Project.id == BackgroundJob.project_id)
            .where(
                BackgroundJob.id == job_id,
                BackgroundJob.archived.is_(False),
                Project.archived.is_(False),
            )
        )
        if job is None:
            raise JobNotFoundError()
        return job

    async def enqueue(self, source: SourceConnection, context: OperationContext) -> BackgroundJob:
        job_id = ingestion_job_id(source.id)
        existing = await self.session.get(BackgroundJob, job_id)
        if existing is not None:
            return existing
        source.status = SourceStatus.QUEUED
        job = BackgroundJob(
            id=job_id,
            project_id=source.project_id,
            source_id=source.id,
            job_type="INGEST_SOURCE",
            deduplication_key=hashlib.sha256(f"INGEST_SOURCE:{source.id}".encode()).hexdigest(),
            request_id=context.request_id,
            correlation_id=context.correlation_id,
            created_by=context.identity.id,
            updated_by=context.identity.id,
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def claim(self, job_id: UUID, stage: str = "INGESTING") -> bool:
        claimed = await self.session.scalar(
            update(BackgroundJob)
            .where(
                BackgroundJob.id == job_id,
                BackgroundJob.status == JobStatus.QUEUED,
                BackgroundJob.cancel_requested.is_(False),
            )
            .values(
                status=JobStatus.RUNNING,
                started_at=utc_now(),
                stage=stage,
                message="Processing the requested background operation.",
                version=BackgroundJob.version + 1,
            )
            .returning(BackgroundJob.id)
        )
        return claimed is not None

    async def cancelled(self, job_id: UUID) -> bool:
        value = await self.session.execute(
            select(BackgroundJob.status, BackgroundJob.cancel_requested).where(
                BackgroundJob.id == job_id
            )
        )
        row = value.one_or_none()
        return row is None or row.status == JobStatus.CANCELLED or bool(row.cancel_requested)

    async def progress(self, job_id: UUID, percentage: int, stage: str = "INGESTING") -> None:
        await self.session.execute(
            update(BackgroundJob)
            .where(
                BackgroundJob.id == job_id,
                BackgroundJob.status == JobStatus.RUNNING,
                BackgroundJob.cancel_requested.is_(False),
            )
            .values(
                progress=percentage,
                stage=stage,
                message="Processing the requested background operation.",
                version=BackgroundJob.version + 1,
            )
        )

    def audit(self, job: BackgroundJob, event_type: str) -> None:
        self.session.add(
            AuditEvent(
                event_type=event_type,
                entity_type="source" if job.job_type == "INGEST_SOURCE" else "job",
                entity_id=job.source_id if job.job_type == "INGEST_SOURCE" else job.id,
                actor_id=job.created_by,
                request_id=job.request_id,
                correlation_id=job.correlation_id,
                details={"job_id": str(job.id), "status": job.status.value},
            )
        )

    async def finish(self, job_id: UUID, status: JobStatus, error_code: str | None = None) -> None:
        job = await self.session.get(BackgroundJob, job_id)
        if job is None or job.status in TERMINAL_JOB_STATUSES:
            return
        if job.cancel_requested:
            status, error_code = JobStatus.CANCELLED, None
        job.status = status
        job.completed_at = utc_now()
        job.stage = status.value
        job.progress = (
            100 if status in {JobStatus.SUCCEEDED, JobStatus.PARTIALLY_SUCCEEDED} else job.progress
        )
        job.error_code = error_code
        job.message = {
            JobStatus.SUCCEEDED: "Source ingestion completed.",
            JobStatus.PARTIALLY_SUCCEEDED: (
                "Source ingestion completed with rejected files. Review the ingestion report."
            ),
            JobStatus.FAILED: (
                "Source ingestion failed. Review the safe error code and ingestion report."
            ),
            JobStatus.CANCELLED: (
                "Source ingestion was cancelled. Previously ingested files remain in history."
            ),
        }[status]
        if job.job_type != "INGEST_SOURCE":
            job.message = "Background operation " + status.value.lower().replace("_", " ") + "."
        if job.source_id is not None and job.job_type == "INGEST_SOURCE":
            source = await self.session.get(SourceConnection, job.source_id)
            if source is not None:
                source.status = {
                    JobStatus.SUCCEEDED: SourceStatus.COMPLETED,
                    JobStatus.PARTIALLY_SUCCEEDED: SourceStatus.PARTIALLY_COMPLETED,
                    JobStatus.FAILED: SourceStatus.FAILED,
                    JobStatus.CANCELLED: SourceStatus.CANCELLED,
                }[status]
                source.completed_at = job.completed_at
        self.audit(
            job,
            (
                "SOURCE_INGESTED"
                if status in {JobStatus.SUCCEEDED, JobStatus.PARTIALLY_SUCCEEDED}
                else "SOURCE_INGESTION_STOPPED"
            )
            if job.job_type == "INGEST_SOURCE"
            else "WORKFLOW_COMPLETED",
        )

    async def cancel(self, job_id: UUID) -> BackgroundJob:
        job = await self.get(job_id)
        # Claim/progress updates must not race with a user's cancellation request.
        await self.session.execute(
            update(BackgroundJob)
            .where(
                BackgroundJob.id == job_id,
                BackgroundJob.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]),
            )
            .values(cancel_requested=True, version=BackgroundJob.version + 1)
            .execution_options(synchronize_session=False)
        )
        await self.session.refresh(job)
        if job.status == JobStatus.CANCELLED:
            return job
        if job.status in TERMINAL_JOB_STATUSES:
            raise JobConflictError()
        if job.status == JobStatus.QUEUED:
            await self.finish(job_id, JobStatus.CANCELLED)
        else:
            job.message = "Cancellation requested. The worker will stop at the next file boundary."
        await self.session.flush()
        return job

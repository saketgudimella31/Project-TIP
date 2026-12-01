import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import DomainError, PermissionDeniedError
from app.core.source_types import JobStatus
from app.db.models.background_job import BackgroundJob
from app.db.models.user import User
from app.db.session import Database
from app.repositories.job_repository import JobRepository
from app.schemas.identity import Identity
from app.services.context import OperationContext

type WorkflowOperation = Callable[[BackgroundJob, OperationContext], Awaitable[JobStatus]]


class WorkflowCancelled(Exception):
    pass


async def checkpoint(database: Database, job_id: UUID, progress: int, stage: str) -> None:
    async with database.transaction() as session:
        repository = JobRepository(session)
        if await repository.cancelled(job_id):
            raise WorkflowCancelled()
        await repository.progress(job_id, progress, stage=stage)


class WorkflowExecutor:
    def __init__(self, database: Database, operation: WorkflowOperation) -> None:
        self.database = database
        self.operation = operation

    async def finish(self, job_id: UUID, status: JobStatus, code: str | None = None) -> None:
        for attempt in range(3):
            try:
                async with self.database.transaction() as session:
                    await JobRepository(session).finish(job_id, status, code)
                return
            except StaleDataError:
                if attempt == 2:
                    raise

    async def execute(self, job_id: UUID) -> None:
        try:
            async with self.database.transaction() as session:
                repository = JobRepository(session)
                job = await repository.get(job_id)
                if not await repository.claim(job_id, stage=job.job_type):
                    return
                actor = await session.get(User, job.created_by)
                if actor is None or actor.archived or not actor.is_active:
                    raise PermissionDeniedError()
                identity = Identity(
                    id=actor.id,
                    subject=actor.external_subject,
                    display_name=actor.display_name,
                    roles=(actor.role,),
                    authentication_mode="enterprise"
                    if actor.identity_provider == "enterprise"
                    else "development",
                )
                context = OperationContext(identity, job.request_id, job.correlation_id)
            status = await self.operation(job, context)
            await self.finish(job_id, status)
        except (WorkflowCancelled, asyncio.CancelledError):
            await self.finish(job_id, JobStatus.CANCELLED)
        except DomainError as error:
            await self.finish(job_id, JobStatus.FAILED, error.code)
        except Exception:
            await self.finish(job_id, JobStatus.FAILED, "WORKFLOW_FAILED")

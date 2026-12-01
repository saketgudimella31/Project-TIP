from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError

from app.core.source_errors import JobConflictError
from app.core.source_types import JobStatus
from app.db.session import Database
from app.repositories.job_repository import JobRepository
from app.schemas.source import JobRead
from app.services.upload_storage import UploadStorage
from app.workers.in_process import BackgroundJobRunner


class JobService:
    def __init__(
        self, database: Database, runner: BackgroundJobRunner, storage: UploadStorage
    ) -> None:
        self.database = database
        self.runner = runner
        self.storage = storage

    async def get(self, job_id: UUID) -> JobRead:
        await self.runner.initialize()
        async with self.database.session() as session:
            result = JobRead.model_validate(await JobRepository(session).get(job_id))
        if result.status == JobStatus.QUEUED:
            await self.runner.submit(job_id)
        return result

    async def cancel(self, job_id: UUID) -> JobRead:
        try:
            async with self.database.transaction() as session:
                job = await JobRepository(session).cancel(job_id)
                result = JobRead.model_validate(job)
        except StaleDataError:
            raise JobConflictError() from None
        if result.status == JobStatus.CANCELLED and result.source_id is not None:
            await self.storage.cleanup(result.source_id)
        return result

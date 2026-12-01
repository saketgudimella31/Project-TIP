import asyncio
from contextlib import aclosing
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.source_errors import RepositoryConfigurationError
from app.core.source_types import JobStatus, SourceKind, SourceStatus
from app.db.models.source import SourceConnection
from app.db.session import Database
from app.integrations.uploads.base import SourceInputProvider
from app.integrations.uploads.chunks import ChunkUploadProvider
from app.integrations.uploads.local import LocalUploadProvider, StagedFile
from app.integrations.uploads.zip_upload import ZipUploadProvider
from app.repositories.job_repository import JobRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.source_repository import SourceRepository
from app.schemas.source import FileIssue
from app.services.file_security import FileValidator, normalize_path
from app.services.upload_storage import UploadStorage


class RepositorySourceResolver(Protocol):
    async def resolve(self, source: SourceConnection) -> tuple[SourceInputProvider, str]: ...


class IngestionCancelled(Exception):
    pass


class IngestionService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        storage: UploadStorage,
        repository_resolver: RepositorySourceResolver | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self.storage = storage
        self.repository_resolver = repository_resolver

    async def provider(self, source: SourceConnection) -> SourceInputProvider:
        file_limit = self.settings.max_file_size_mb * 1024 * 1024
        if source.kind == SourceKind.FILES:
            return LocalUploadProvider(
                source.id,
                [StagedFile.model_validate(entry) for entry in source.manifest],
                self.storage,
                file_limit,
            )
        if source.kind == SourceKind.ZIP:
            staged = StagedFile.model_validate(source.manifest[0])
            path = await asyncio.to_thread(self.storage.path, source.id, staged.staged_id)
            return ZipUploadProvider(path, self.settings)
        if source.kind == SourceKind.CHUNKS:
            async with self.database.session() as session:
                parts = await SourceRepository(session).parts(source.id)
            return ChunkUploadProvider(source.id, parts, self.storage, file_limit)
        if self.repository_resolver is None:
            raise RepositoryConfigurationError()
        provider, commit = await self.repository_resolver.resolve(source)
        async with self.database.transaction() as session:
            current = await SourceRepository(session).get(source.project_id, source.id)
            current.resolved_commit = commit
        return provider

    async def _finish(self, job_id: UUID, status: JobStatus, code: str | None = None) -> None:
        for attempt in range(2):
            try:
                async with self.database.transaction() as session:
                    await JobRepository(session).finish(job_id, status, code)
                return
            except StaleDataError:
                if attempt:
                    raise

    async def execute(self, job_id: UUID) -> None:
        source: SourceConnection | None = None
        try:
            async with self.database.transaction() as session:
                jobs = JobRepository(session)
                if not await jobs.claim(job_id):
                    return
                job = await jobs.get(job_id)
                if job.source_id is None:
                    raise RepositoryConfigurationError()
                source = await SourceRepository(session).get(job.project_id, job.source_id)
                await ProjectRepository(session).get(source.project_id)
                source.status = SourceStatus.PROCESSING
            provider = await self.provider(source)
            validator = FileValidator(self.settings)
            processed = source.rejected_file_count
            total_bytes = 0
            async with aclosing(provider.files()) as files:
                async for candidate in files:
                    async with self.database.session() as session:
                        if await JobRepository(session).cancelled(job_id):
                            raise IngestionCancelled()
                    processed += 1
                    total_bytes += len(candidate.data)
                    if (
                        processed > self.settings.max_archive_files
                        or total_bytes > self.settings.max_archive_extracted_size_mb * 1024 * 1024
                    ):
                        from app.core.source_errors import FileTooLargeError

                        raise FileTooLargeError()
                    try:
                        if candidate.error is not None:
                            raise candidate.error
                        normalized = await asyncio.to_thread(
                            validator.normalize,
                            candidate.relative_path,
                            candidate.data,
                            candidate.declared_mime,
                        )
                        async with self.database.transaction() as session:
                            await ProjectRepository(session).get(source.project_id)
                            repository = SourceRepository(session)
                            current = await repository.get(source.project_id, source.id)
                            await repository.store_file(current, normalized)
                    except DomainError as error:
                        try:
                            path: str | None = normalize_path(candidate.relative_path)
                        except DomainError:
                            path = None
                        async with self.database.transaction() as session:
                            repository = SourceRepository(session)
                            current = await repository.get(source.project_id, source.id)
                            repository.issue(
                                current,
                                FileIssue(
                                    relative_path=path, code=error.code, message=error.message
                                ),
                            )
                    async with self.database.transaction() as session:
                        await JobRepository(session).progress(
                            job_id,
                            min(
                                95,
                                5
                                + processed * 90 // max(source.received_file_count, processed + 1),
                            ),
                        )
            async with self.database.transaction() as session:
                current = await SourceRepository(session).get(source.project_id, source.id)
                current.received_file_count = max(current.received_file_count, processed)
                status = JobStatus.SUCCEEDED
                if current.rejected_file_count:
                    status = JobStatus.PARTIALLY_SUCCEEDED
                if current.accepted_file_count == 0:
                    status = JobStatus.FAILED
            await self._finish(
                job_id, status, "NO_SUPPORTED_FILES" if status == JobStatus.FAILED else None
            )
        except (IngestionCancelled, asyncio.CancelledError):
            await self._finish(job_id, JobStatus.CANCELLED)
        except DomainError as error:
            await self._finish(job_id, JobStatus.FAILED, error.code)
        except Exception:
            await self._finish(job_id, JobStatus.FAILED, "INGESTION_FAILED")
        finally:
            if source is not None:
                await self.storage.cleanup(source.id)

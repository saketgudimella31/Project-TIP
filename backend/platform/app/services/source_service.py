import asyncio
import base64
import binascii
import hashlib
import json
from collections.abc import AsyncIterator, Sequence
from datetime import timedelta
from itertools import groupby
from pathlib import PurePosixPath
from typing import Protocol
from uuid import UUID, uuid4, uuid5

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.exceptions import DomainError, InvalidRequestError, UploadTooLargeError
from app.core.source_errors import (
    FileTooLargeError,
    SourceConflictError,
    UnsupportedFileTypeError,
    UploadExpiredError,
    UploadIncompleteError,
)
from app.core.source_types import SourceKind, SourceStatus
from app.core.time import utc_now
from app.db.models.background_job import BackgroundJob
from app.db.models.source import SourceConnection, UploadPart
from app.integrations.repositories.base import parse_repository
from app.integrations.uploads.local import StagedFile
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.job_repository import JobRepository, ingestion_job_id
from app.repositories.project_repository import ProjectRepository
from app.repositories.source_repository import SourceRepository
from app.schemas.repository import RepositorySelection
from app.schemas.source import (
    ChunkUploadRequest,
    CompleteUploadRequest,
    FileIssue,
    FileQuery,
    InventoryQuery,
    InventoryRead,
    JobRead,
    PartQuery,
    ReportQuery,
    SourceFileRead,
    SourceQuery,
    SourceRead,
    UploadPartRead,
    UploadReceipt,
)
from app.services.context import OperationContext
from app.services.file_security import FileValidator, normalize_path, path_key
from app.services.upload_storage import UploadStorage
from app.workers.in_process import BackgroundJobRunner


class UploadedFile(Protocol):
    @property
    def filename(self) -> str | None: ...

    @property
    def content_type(self) -> str | None: ...

    async def read(self, size: int = -1) -> bytes: ...


class SourceService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: UploadStorage,
        runner: BackgroundJobRunner,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage
        self.runner = runner
        self.sources = SourceRepository(session)

    def source_id(self, project_id: UUID, kind: SourceKind, idempotency_key: UUID | None) -> UUID:
        return uuid5(project_id, f"{kind.value}:{idempotency_key}") if idempotency_key else uuid4()

    async def _authorize_write(self, project_id: UUID, context: OperationContext) -> None:
        async with self.session.begin():
            await ProjectRepository(self.session).get(project_id)
            await IdentityRepository(self.session).ensure(context.identity)

    def _new_source(
        self, project_id: UUID, source_id: UUID, kind: SourceKind, context: OperationContext
    ) -> SourceConnection:
        return SourceConnection(
            id=source_id,
            project_id=project_id,
            kind=kind,
            expires_at=utc_now() + timedelta(hours=self.settings.upload_session_ttl_hours),
            created_by=context.identity.id,
            updated_by=context.identity.id,
        )

    async def _receipt(self, source: SourceConnection, duplicate: bool = False) -> UploadReceipt:
        job = await self.session.get(BackgroundJob, ingestion_job_id(source.id))
        read = SourceRead.model_validate(source).model_copy(
            update={"job_id": job.id if job else None}
        )
        return UploadReceipt(
            source=read, job=JobRead.model_validate(job) if job else None, duplicate=duplicate
        )

    async def upload_files(
        self,
        project_id: UUID,
        files: Sequence[UploadedFile],
        paths: list[str] | None,
        context: OperationContext,
        idempotency_key: UUID | None,
        *,
        archive: bool = False,
    ) -> UploadReceipt:
        if (
            not files
            or len(files) > self.settings.max_archive_files
            or (archive and len(files) != 1)
        ):
            raise InvalidRequestError()
        if paths is not None and len(paths) != len(files):
            raise InvalidRequestError()
        await self._authorize_write(project_id, context)
        await self.runner.initialize()
        kind = SourceKind.ZIP if archive else SourceKind.FILES
        source_id = self.source_id(project_id, kind, idempotency_key)
        staged: list[StagedFile] = []
        issues: list[FileIssue] = []
        retained = False
        validator = FileValidator(self.settings)
        try:
            for index, upload in enumerate(files):
                supplied_path = paths[index] if paths else upload.filename or ""
                safe_path: str | None = None
                try:
                    safe_path = normalize_path(supplied_path)
                    if archive:
                        if PurePosixPath(safe_path).suffix.lower() != ".zip":
                            raise UnsupportedFileTypeError()
                    else:
                        validator.validate_path(safe_path)

                    async def chunks(file: UploadedFile = upload) -> AsyncIterator[bytes]:
                        while data := await file.read(1024 * 1024):
                            yield data

                    limit = (
                        self.settings.max_upload_size_mb
                        if archive
                        else self.settings.max_file_size_mb
                    )
                    saved = await self.storage.write(
                        source_id, uuid4(), chunks(), limit * 1024 * 1024
                    )
                    staged.append(
                        StagedFile(
                            relative_path=safe_path,
                            staged_id=saved.staged_id,
                            size_bytes=saved.size_bytes,
                            content_hash=saved.content_hash,
                            declared_mime=upload.content_type,
                        )
                    )
                except DomainError as error:
                    issues.append(
                        FileIssue(relative_path=safe_path, code=error.code, message=error.message)
                    )
            fingerprint = hashlib.sha256(
                json.dumps(
                    {
                        "kind": kind.value,
                        "files": sorted(
                            (entry.relative_path, entry.content_hash, entry.size_bytes)
                            for entry in staged
                        ),
                        "issues": sorted(
                            (issue.relative_path or "", issue.code) for issue in issues
                        ),
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            async with self.session.begin():
                await ProjectRepository(self.session).get(project_id)
                existing = await self.session.get(SourceConnection, source_id)
                if existing is not None:
                    if existing.project_id != project_id or existing.fingerprint != fingerprint:
                        raise SourceConflictError()
                    receipt = await self._receipt(existing, duplicate=True)
                else:
                    source = self._new_source(project_id, source_id, kind, context)
                    source.fingerprint = fingerprint
                    source.manifest = [entry.model_dump(mode="json") for entry in staged]
                    source.issues = [issue.model_dump() for issue in issues]
                    source.rejected_file_count = len(issues)
                    source.received_file_count = 0 if archive else len(files)
                    source.received_bytes = sum(entry.size_bytes for entry in staged)
                    self.session.add(source)
                    await self.session.flush()
                    await JobRepository(self.session).enqueue(source, context)
                    AuditRepository(self.session).record(
                        "SOURCE_UPLOADED",
                        "source",
                        source.id,
                        context,
                        {"received_files": len(files), "received_bytes": source.received_bytes},
                    )
                    receipt = await self._receipt(source)
            retained = not receipt.duplicate
        except (IntegrityError, StaleDataError):
            raise SourceConflictError() from None
        finally:
            if not retained:
                for entry in staged:
                    await self.storage.remove_part(source_id, entry.staged_id)
        if receipt.job is not None:
            await self.runner.submit(receipt.job.id)
        return receipt

    async def upload_chunk(
        self,
        project_id: UUID,
        payload: ChunkUploadRequest,
        context: OperationContext,
        idempotency_key: UUID | None,
    ) -> UploadReceipt:
        path, _ = FileValidator(self.settings).validate_path(payload.relative_path)
        if payload.total_chunks > self.settings.max_chunks_per_file:
            raise UploadTooLargeError()
        limit = (
            min(self.settings.max_upload_chunk_size_mb, self.settings.max_file_size_mb)
            * 1024
            * 1024
        )
        if len(payload.content_base64) > ((limit + 2) // 3) * 4:
            raise FileTooLargeError()
        try:
            data = await asyncio.to_thread(base64.b64decode, payload.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise InvalidRequestError() from None
        if len(data) > limit:
            raise FileTooLargeError()
        await self._authorize_write(project_id, context)
        await self.runner.initialize()
        source_id = payload.source_id or self.source_id(
            project_id, SourceKind.CHUNKS, idempotency_key
        )

        async def chunks() -> AsyncIterator[bytes]:
            yield data

        staged = await self.storage.write(source_id, uuid4(), chunks(), limit)
        retained = False
        try:
            async with self.session.begin():
                await ProjectRepository(self.session).get(project_id)
                source = await self.session.get(SourceConnection, source_id)
                if source is None:
                    if payload.source_id is not None:
                        from app.core.source_errors import SourceNotFoundError

                        raise SourceNotFoundError()
                    source = self._new_source(project_id, source_id, SourceKind.CHUNKS, context)
                    self.session.add(source)
                    await self.session.flush()
                    AuditRepository(self.session).record(
                        "SOURCE_UPLOAD_STARTED", "source", source.id, context
                    )
                source = await self.sources.get(project_id, source_id)
                if source.kind != SourceKind.CHUNKS:
                    raise SourceConflictError()
                parts = await self.sources.parts(source.id)
                group = [part for part in parts if part.path_key == path_key(path)]
                if group and any(
                    part.relative_path != path
                    or part.total_chunks != payload.total_chunks
                    or part.expected_file_hash != payload.expected_file_hash
                    for part in group
                ):
                    raise SourceConflictError()
                existing = next(
                    (part for part in group if part.chunk_index == payload.chunk_index), None
                )
                if existing is not None:
                    if existing.content_hash != staged.content_hash:
                        raise SourceConflictError()
                    receipt = await self._receipt(source, duplicate=True)
                else:
                    if source.expires_at <= utc_now():
                        raise UploadExpiredError()
                    if source.status != SourceStatus.UPLOADING:
                        raise SourceConflictError()
                    if len(parts) >= self.settings.max_upload_parts or (
                        not group and source.received_file_count >= self.settings.max_archive_files
                    ):
                        raise UploadTooLargeError()
                    if (
                        sum(part.size_bytes for part in group) + len(data)
                        > self.settings.max_file_size_mb * 1024 * 1024
                    ):
                        raise FileTooLargeError()
                    if (
                        source.received_bytes + len(data)
                        > self.settings.max_archive_extracted_size_mb * 1024 * 1024
                    ):
                        raise UploadTooLargeError()
                    self.session.add(
                        UploadPart(
                            source_id=source.id,
                            relative_path=path,
                            path_key=path_key(path),
                            chunk_index=payload.chunk_index,
                            total_chunks=payload.total_chunks,
                            size_bytes=len(data),
                            content_hash=staged.content_hash,
                            expected_file_hash=payload.expected_file_hash,
                            staged_id=staged.staged_id,
                            created_by=context.identity.id,
                        )
                    )
                    source.received_bytes += len(data)
                    source.received_file_count += not group
                    source.updated_by = context.identity.id
                    source.updated_at = utc_now()
                    await self.session.flush()
                    receipt = await self._receipt(source)
            retained = not receipt.duplicate
            return receipt
        except (IntegrityError, StaleDataError):
            raise SourceConflictError() from None
        finally:
            if not retained:
                await self.storage.remove_part(source_id, staged.staged_id)

    async def complete(
        self,
        project_id: UUID,
        source_id: UUID,
        payload: CompleteUploadRequest,
        context: OperationContext,
    ) -> UploadReceipt:
        try:
            async with self.session.begin():
                await ProjectRepository(self.session).get(project_id)
                await IdentityRepository(self.session).ensure(context.identity)
                source = await self.sources.get(project_id, source_id)
                job = await self.session.get(BackgroundJob, ingestion_job_id(source.id))
                if job is not None:
                    receipt = await self._receipt(source, duplicate=True)
                else:
                    if source.expires_at <= utc_now():
                        raise UploadExpiredError()
                    if source.kind != SourceKind.CHUNKS or source.status != SourceStatus.UPLOADING:
                        raise SourceConflictError()
                    parts = await self.sources.parts(source.id)
                    groups = [
                        list(group)
                        for _, group in groupby(parts, key=lambda part: part.relative_path)
                    ]
                    if not groups or any(
                        len(group) != group[0].total_chunks
                        or [part.chunk_index for part in group]
                        != list(range(group[0].total_chunks))
                        for group in groups
                    ):
                        raise UploadIncompleteError()
                    if (
                        payload.expected_file_count is not None
                        and payload.expected_file_count != len(groups)
                    ):
                        raise UploadIncompleteError()
                    if (
                        payload.expected_total_bytes is not None
                        and payload.expected_total_bytes != sum(part.size_bytes for part in parts)
                    ):
                        raise UploadIncompleteError()
                    await JobRepository(self.session).enqueue(source, context)
                    AuditRepository(self.session).record(
                        "SOURCE_UPLOADED",
                        "source",
                        source.id,
                        context,
                        {"received_files": source.received_file_count},
                    )
                    receipt = await self._receipt(source)
        except (IntegrityError, StaleDataError):
            raise SourceConflictError() from None
        if receipt.job is not None:
            await self.runner.submit(receipt.job.id)
        return receipt

    async def repository(
        self,
        project_id: UUID,
        payload: RepositorySelection,
        context: OperationContext,
        idempotency_key: UUID | None,
    ) -> UploadReceipt:
        address = parse_repository(payload, self.settings)
        if len(payload.paths) > self.settings.max_archive_files:
            raise UploadTooLargeError()
        kind = SourceKind.GITHUB if payload.provider == "github" else SourceKind.GITLAB
        source_id = self.source_id(project_id, kind, idempotency_key)
        fingerprint = hashlib.sha256(
            json.dumps(
                {
                    "url": address.url,
                    "reference": payload.reference,
                    "paths": sorted(payload.paths),
                    "include_all": payload.include_all,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
        try:
            async with self.session.begin():
                await ProjectRepository(self.session).get(project_id)
                await IdentityRepository(self.session).ensure(context.identity)
                existing = await self.session.get(SourceConnection, source_id)
                if existing is not None:
                    if existing.fingerprint != fingerprint:
                        raise SourceConflictError()
                    receipt = await self._receipt(existing, duplicate=True)
                else:
                    source = self._new_source(project_id, source_id, kind, context)
                    source.repository_url = address.url
                    source.reference = payload.reference
                    source.selected_paths = payload.paths
                    source.include_all = payload.include_all
                    source.received_file_count = len(payload.paths)
                    source.fingerprint = fingerprint
                    self.session.add(source)
                    await self.session.flush()
                    await JobRepository(self.session).enqueue(source, context)
                    AuditRepository(self.session).record(
                        "REPOSITORY_INGESTION_REQUESTED",
                        "source",
                        source.id,
                        context,
                        {"selected_count": len(payload.paths), "include_all": payload.include_all},
                    )
                    receipt = await self._receipt(source)
        except (IntegrityError, StaleDataError):
            raise SourceConflictError() from None
        if receipt.job:
            await self.runner.submit(receipt.job.id)
        return receipt

    async def get_source(self, project_id: UUID, source_id: UUID) -> SourceRead:
        await ProjectRepository(self.session).get(project_id)
        return (await self._receipt(await self.sources.get(project_id, source_id))).source

    async def list_sources(
        self, project_id: UUID, query: SourceQuery
    ) -> tuple[list[SourceRead], int]:
        await ProjectRepository(self.session).get(project_id)
        sources, total = await self.sources.list_sources(project_id, query)
        rows = await self.session.execute(
            select(BackgroundJob.source_id, BackgroundJob.id).where(
                BackgroundJob.source_id.in_([source.id for source in sources]),
                BackgroundJob.job_type == "INGEST_SOURCE",
            )
        )
        jobs = {row.source_id: row.id for row in rows}
        return [
            SourceRead.model_validate(source).model_copy(update={"job_id": jobs.get(source.id)})
            for source in sources
        ], total

    async def list_files(
        self, project_id: UUID, source_id: UUID, query: FileQuery
    ) -> tuple[list[SourceFileRead], int]:
        await ProjectRepository(self.session).get(project_id)
        await self.sources.get(project_id, source_id)
        files, total = await self.sources.files(source_id, query)
        return [SourceFileRead.model_validate(file) for file in files], total

    async def inventory(
        self, project_id: UUID, query: InventoryQuery
    ) -> tuple[list[InventoryRead], int]:
        await ProjectRepository(self.session).get(project_id)
        if query.source_id is not None:
            await self.sources.get(project_id, query.source_id)
        items, total = await self.sources.inventory(project_id, query)
        return [InventoryRead.model_validate(item) for item in items], total

    async def report(
        self, project_id: UUID, source_id: UUID, query: ReportQuery
    ) -> tuple[list[FileIssue], int]:
        await ProjectRepository(self.session).get(project_id)
        source = await self.sources.get(project_id, source_id)
        issues = [FileIssue.model_validate(issue) for issue in source.issues]
        if query.severity is not None:
            issues = [issue for issue in issues if issue.severity == query.severity]
        issues.sort(
            key=lambda issue: (issue.relative_path or "", issue.code),
            reverse=query.sort_order == "desc",
        )
        start = (query.page - 1) * query.page_size
        return issues[start : start + query.page_size], len(issues)

    async def parts(
        self, project_id: UUID, source_id: UUID, query: PartQuery
    ) -> tuple[list[UploadPartRead], int]:
        await ProjectRepository(self.session).get(project_id)
        await self.sources.get(project_id, source_id)
        if query.relative_path is not None:
            query.relative_path = normalize_path(query.relative_path)
        parts, total = await self.sources.list_parts(source_id, query)
        return [UploadPartRead.model_validate(part) for part in parts], total

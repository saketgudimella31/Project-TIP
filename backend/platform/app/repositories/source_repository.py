from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core.source_errors import SourceConflictError, SourceNotFoundError
from app.core.source_types import InventoryKind, RedactionStatus
from app.db.models.source import SourceConnection, SourceFile, SourceInventoryItem, UploadPart
from app.schemas.source import FileIssue, FileQuery, InventoryQuery, PartQuery, SourceQuery
from app.services.file_security import NormalizedFile, path_key


class SourceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, project_id: UUID, source_id: UUID) -> SourceConnection:
        source = await self.session.get(SourceConnection, source_id)
        if source is None or source.project_id != project_id or source.archived:
            raise SourceNotFoundError()
        return source

    async def list_sources(
        self, project_id: UUID, query: SourceQuery
    ) -> tuple[list[SourceConnection], int]:
        filters = [SourceConnection.project_id == project_id, SourceConnection.archived.is_(False)]
        if query.kind is not None:
            filters.append(SourceConnection.kind == query.kind)
        if query.status is not None:
            filters.append(SourceConnection.status == query.status)
        sort = (
            SourceConnection.created_at
            if query.sort_by == "created_at"
            else SourceConnection.updated_at
        )
        order = sort.desc() if query.sort_order == "desc" else sort.asc()
        total = await self.session.scalar(select(func.count(SourceConnection.id)).where(*filters))
        statement = (
            select(SourceConnection)
            .options(
                defer(SourceConnection.manifest),
                defer(SourceConnection.issues),
                defer(SourceConnection.selected_paths),
            )
            .where(*filters)
            .order_by(order, SourceConnection.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list((await self.session.scalars(statement)).all()), total or 0

    async def parts(self, source_id: UUID) -> list[UploadPart]:
        return list(
            (
                await self.session.scalars(
                    select(UploadPart)
                    .where(UploadPart.source_id == source_id)
                    .order_by(UploadPart.relative_path, UploadPart.chunk_index)
                )
            ).all()
        )

    async def list_parts(self, source_id: UUID, query: PartQuery) -> tuple[list[UploadPart], int]:
        filters = [UploadPart.source_id == source_id]
        if query.relative_path is not None:
            filters.append(UploadPart.path_key == path_key(query.relative_path))
        total = await self.session.scalar(select(func.count(UploadPart.id)).where(*filters))
        order = (
            UploadPart.relative_path.desc()
            if query.sort_order == "desc"
            else UploadPart.relative_path.asc()
        )
        statement = (
            select(UploadPart)
            .where(*filters)
            .order_by(order, UploadPart.chunk_index)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list((await self.session.scalars(statement)).all()), total or 0

    async def files(self, source_id: UUID, query: FileQuery) -> tuple[list[SourceFile], int]:
        filters = [SourceFile.source_id == source_id, SourceFile.archived.is_(False)]
        if query.language:
            filters.append(SourceFile.language == query.language)
        if query.search:
            filters.append(
                func.lower(SourceFile.relative_path).contains(query.search.lower(), autoescape=True)
            )
        total = await self.session.scalar(select(func.count(SourceFile.id)).where(*filters))
        order = (
            SourceFile.relative_path.desc()
            if query.sort_order == "desc"
            else SourceFile.relative_path.asc()
        )
        statement = (
            select(SourceFile)
            .options(defer(SourceFile.content))
            .where(*filters)
            .order_by(order, SourceFile.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list((await self.session.scalars(statement)).all()), total or 0

    async def inventory(
        self, project_id: UUID, query: InventoryQuery
    ) -> tuple[list[SourceInventoryItem], int]:
        filters = [
            SourceInventoryItem.project_id == project_id,
            SourceInventoryItem.archived.is_(False),
        ]
        if query.source_id:
            filters.append(SourceInventoryItem.source_id == query.source_id)
        if query.kind:
            filters.append(SourceInventoryItem.kind == query.kind)
        if query.language:
            filters.append(SourceInventoryItem.language == query.language)
        if query.category:
            filters.append(SourceInventoryItem.category == query.category)
        if query.search:
            filters.append(
                func.lower(SourceInventoryItem.relative_path).contains(
                    query.search.lower(), autoescape=True
                )
            )
        total = await self.session.scalar(
            select(func.count(SourceInventoryItem.id)).where(*filters)
        )
        sort = (
            SourceInventoryItem.relative_path
            if query.sort_by == "relative_path"
            else SourceInventoryItem.created_at
        )
        order = sort.desc() if query.sort_order == "desc" else sort.asc()
        statement = (
            select(SourceInventoryItem)
            .where(*filters)
            .order_by(order, SourceInventoryItem.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list((await self.session.scalars(statement)).all()), total or 0

    def issue(self, source: SourceConnection, issue: FileIssue) -> None:
        source.issues = [*source.issues, issue.model_dump()]
        if issue.severity == "REJECTED":
            source.rejected_file_count += 1

    async def store_file(self, source: SourceConnection, file: NormalizedFile) -> None:
        key = path_key(file.relative_path)
        existing = await self.session.scalar(
            select(SourceFile)
            .options(defer(SourceFile.content))
            .where(SourceFile.source_id == source.id, SourceFile.path_key == key)
        )
        if existing is not None:
            if (
                existing.content_hash != file.content_hash
                or existing.relative_path != file.relative_path
            ):
                raise SourceConflictError()
            source.duplicate_file_count += 1
            self.issue(
                source,
                FileIssue(
                    relative_path=file.relative_path,
                    code="DUPLICATE_FILE",
                    message="An identical file at this path was already received.",
                    severity="INFO",
                ),
            )
            return
        duplicate_id = await self.session.scalar(
            select(SourceFile.id)
            .where(
                SourceFile.project_id == source.project_id,
                SourceFile.content_hash == file.content_hash,
                SourceFile.archived.is_(False),
            )
            .order_by(SourceFile.created_at, SourceFile.id)
            .limit(1)
        )
        record = SourceFile(
            project_id=source.project_id,
            source_id=source.id,
            relative_path=file.relative_path,
            path_key=key,
            extension=file.extension,
            language=file.language,
            mime_type=file.mime_type,
            size_bytes=file.size_bytes,
            content_hash=file.content_hash,
            sanitized_hash=file.sanitized_hash,
            content=file.content,
            line_count=file.line_count,
            redaction_status=file.redaction_status,
            redaction_count=file.redaction_count,
            duplicate_of_file_id=duplicate_id,
            category=file.category,
            framework_indicators=list(file.framework_indicators),
            created_by=source.created_by,
            updated_by=source.created_by,
        )
        self.session.add(record)
        await self.session.flush()
        parent_paths = [str(parent) for parent in PurePosixPath(file.relative_path).parents]
        existing_parents = set(
            (
                await self.session.scalars(
                    select(SourceInventoryItem.path_key).where(
                        SourceInventoryItem.source_id == source.id,
                        SourceInventoryItem.kind == InventoryKind.DIRECTORY,
                        SourceInventoryItem.path_key.in_(
                            [path_key(parent) for parent in parent_paths]
                        ),
                    )
                )
            ).all()
        )
        for parent in parent_paths:
            if path_key(parent) not in existing_parents:
                self.session.add(
                    SourceInventoryItem(
                        project_id=source.project_id,
                        source_id=source.id,
                        kind=InventoryKind.DIRECTORY,
                        relative_path=parent,
                        path_key=path_key(parent),
                        category="directory",
                        framework_indicators=[],
                        created_by=source.created_by,
                        updated_by=source.created_by,
                    )
                )
        self.session.add(
            SourceInventoryItem(
                project_id=source.project_id,
                source_id=source.id,
                file_id=record.id,
                kind=InventoryKind.FILE,
                relative_path=file.relative_path,
                path_key=key,
                language=file.language,
                category=file.category,
                framework_indicators=list(file.framework_indicators),
                uncertainty=(
                    "Filename and text-marker inventory only; semantic source analysis is deferred."
                ),
                created_by=source.created_by,
                updated_by=source.created_by,
            )
        )
        source.accepted_file_count += 1
        source.duplicate_file_count += duplicate_id is not None
        if file.redaction_status == RedactionStatus.REDACTED:
            self.issue(
                source,
                FileIssue(
                    relative_path=file.relative_path,
                    code="SECRETS_REDACTED",
                    message="Detected secret patterns were redacted before persistence.",
                    severity="WARNING",
                ),
            )

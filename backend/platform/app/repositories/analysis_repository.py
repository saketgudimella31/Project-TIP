from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError, InvalidEvidenceError
from app.core.source_types import JobStatus, SourceStatus
from app.db.models import AnalysisRun, BackgroundJob, SourceChunk, SourceConnection, SourceFile
from app.repositories.project_repository import ProjectRepository
from app.schemas.analysis import AnalysisQuery, ChunkQuery, EvidenceRead


def evidence_read(chunk: SourceChunk) -> EvidenceRead:
    return EvidenceRead.model_validate(
        {
            **{
                name: getattr(chunk, name)
                for name in EvidenceRead.model_fields
                if name not in {"snippet", "snippet_truncated"}
            },
            "snippet": chunk.content[:1200],
            "snippet_truncated": len(chunk.content) > 1200,
        }
    )


class AnalysisRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def validate_sources(self, project_id: UUID, source_ids: list[UUID]) -> None:
        await ProjectRepository(self.session).get(project_id)
        found = set(
            (
                await self.session.scalars(
                    select(SourceConnection.id).where(
                        SourceConnection.project_id == project_id,
                        SourceConnection.id.in_(source_ids),
                        SourceConnection.archived.is_(False),
                        SourceConnection.status.in_(
                            [SourceStatus.COMPLETED, SourceStatus.PARTIALLY_COMPLETED]
                        ),
                    )
                )
            ).all()
        )
        if found != set(source_ids):
            raise InvalidEvidenceError()

    async def get(self, run_id: UUID) -> AnalysisRun:
        run = await self.session.get(AnalysisRun, run_id)
        if run is None:
            raise EntityNotFoundError()
        await ProjectRepository(self.session).get(run.project_id)
        return run

    async def files(self, project_id: UUID, source_ids: list[UUID], limit: int) -> list[UUID]:
        return list(
            (
                await self.session.scalars(
                    select(SourceFile.id)
                    .where(
                        SourceFile.project_id == project_id,
                        SourceFile.source_id.in_(source_ids),
                        SourceFile.archived.is_(False),
                    )
                    .order_by(SourceFile.relative_path, SourceFile.id)
                    .limit(limit)
                )
            ).all()
        )

    async def selected_chunks(self, project_id: UUID, chunk_ids: list[UUID]) -> list[SourceChunk]:
        chunks = list(
            (
                await self.session.scalars(
                    select(SourceChunk)
                    .join(AnalysisRun)
                    .join(BackgroundJob, AnalysisRun.job_id == BackgroundJob.id)
                    .where(
                        SourceChunk.project_id == project_id,
                        SourceChunk.id.in_(chunk_ids),
                        BackgroundJob.status.in_(
                            [JobStatus.SUCCEEDED, JobStatus.PARTIALLY_SUCCEEDED]
                        ),
                    )
                    .order_by(SourceChunk.relative_path, SourceChunk.chunk_number)
                )
            ).all()
        )
        if len(chunks) != len(set(chunk_ids)):
            raise InvalidEvidenceError()
        return chunks

    async def runs(self, project_id: UUID, query: AnalysisQuery) -> tuple[list[AnalysisRun], int]:
        filters = [AnalysisRun.project_id == project_id]
        if query.status is not None:
            filters.append(BackgroundJob.status == query.status)
        total = await self.session.scalar(
            select(func.count(AnalysisRun.id)).join(BackgroundJob).where(*filters)
        )
        order = (
            AnalysisRun.created_at.desc()
            if query.sort_order == "desc"
            else AnalysisRun.created_at.asc()
        )
        rows = await self.session.scalars(
            select(AnalysisRun)
            .join(BackgroundJob)
            .where(*filters)
            .order_by(order, AnalysisRun.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

    async def chunks(self, project_id: UUID, query: ChunkQuery) -> tuple[list[SourceChunk], int]:
        filters = [SourceChunk.project_id == project_id]
        for name in ("analysis_run_id", "file_id", "language", "component_type"):
            value = getattr(query, name)
            if value is not None:
                filters.append(getattr(SourceChunk, name) == value)
        total = await self.session.scalar(select(func.count(SourceChunk.id)).where(*filters))
        order = (
            SourceChunk.relative_path.desc()
            if query.sort_order == "desc"
            else SourceChunk.relative_path.asc()
        )
        rows = await self.session.scalars(
            select(SourceChunk)
            .where(*filters)
            .order_by(order, SourceChunk.chunk_number, SourceChunk.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

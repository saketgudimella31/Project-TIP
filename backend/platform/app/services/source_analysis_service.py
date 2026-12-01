import asyncio
from typing import Any
from uuid import UUID

from app.analyzers.base import SourceAnalyzer
from app.analyzers.chunking import chunk_source
from app.analyzers.configuration_analyzer import ConfigurationAnalyzer
from app.analyzers.python_analyzer import PythonAnalyzer
from app.analyzers.sql_analyzer import SQLAnalyzer
from app.core.config import Settings
from app.core.domain_errors import EntityNotFoundError, InputLimitError
from app.core.source_types import JobStatus, RedactionStatus
from app.db.models import AnalysisRun, BackgroundJob, SourceChunk, SourceFile
from app.db.session import Database
from app.repositories.analysis_repository import AnalysisRepository, evidence_read
from app.repositories.project_repository import ProjectRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.analysis import (
    AnalysisQuery,
    AnalysisRead,
    AnalysisRequest,
    ChunkQuery,
    EvidenceRead,
)
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class SourceAnalysisService:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def start(
        self,
        project_id: UUID,
        payload: AnalysisRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            await AnalysisRepository(session).validate_sources(project_id, payload.source_ids)
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "ANALYZE_SOURCE", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                run = AnalysisRun(
                    project_id=project_id,
                    job_id=job.id,
                    source_ids=[str(value) for value in payload.source_ids],
                    created_by=context.identity.id,
                )
                session.add(run)
                await session.flush()
                run_id = run.id
                job.payload = {**job.payload, "run_id": str(run.id)}
                await session.flush()
            result = WorkflowReceipt(
                run_id=run_id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        run_id = UUID(str(job.payload["run_id"]))
        async with self.database.session() as session:
            repository = AnalysisRepository(session)
            run = await repository.get(run_id)
            file_ids = await repository.files(
                job.project_id,
                [UUID(value) for value in run.source_ids],
                self.settings.analysis_max_files + 1,
            )
        if not file_ids or len(file_ids) > self.settings.analysis_max_files:
            raise InputLimitError()
        for index, file_id in enumerate(file_ids):
            await checkpoint(
                self.database, job.id, min(95, 5 + index * 90 // len(file_ids)), "ANALYZING_SOURCE"
            )
            async with self.database.session() as session:
                source_file = await session.get(SourceFile, file_id)
                if source_file is None:
                    raise EntityNotFoundError()
            sanitized = await asyncio.to_thread(PatternSecretRedactor().redact, source_file.content)
            analyzer: SourceAnalyzer = (
                PythonAnalyzer()
                if source_file.language == "python"
                else SQLAnalyzer()
                if source_file.language == "sql"
                else ConfigurationAnalyzer()
            )
            analysis = await asyncio.to_thread(
                analyzer.analyze, sanitized.text, source_file.relative_path
            )
            drafts = await asyncio.to_thread(
                chunk_source,
                sanitized.text,
                source_file.relative_path,
                analysis,
                self.settings.analysis_chunk_characters,
            )
            async with self.database.transaction() as session:
                run = await AnalysisRepository(session).get(run_id)
                for draft in drafts:
                    session.add(
                        SourceChunk(
                            project_id=job.project_id,
                            source_id=source_file.source_id,
                            file_id=file_id,
                            analysis_run_id=run.id,
                            relative_path=source_file.relative_path,
                            language=source_file.language,
                            created_by=context.identity.id,
                            redaction_status=RedactionStatus.REDACTED.value
                            if sanitized.count
                            else source_file.redaction_status.value,
                            **draft.model_dump(),
                        )
                    )
                run.files_processed += 1
                run.chunks_created += len(drafts)
                run.components_detected += len(analysis.components)
                run.file_results = [
                    *run.file_results,
                    {
                        "file_id": str(file_id),
                        "relative_path": source_file.relative_path,
                        "components": [
                            component.model_dump(mode="json")
                            for component in analysis.components[:500]
                        ],
                        "limitations": analysis.limitations,
                    },
                ]
                if analysis.limitations:
                    run.limitations = [
                        *run.limitations,
                        {"file_id": str(file_id), "notes": analysis.limitations},
                    ]
        return JobStatus.SUCCEEDED

    async def read(self, run_id: UUID) -> AnalysisRead:
        async with self.database.session() as session:
            run = await AnalysisRepository(session).get(run_id)
            job = await session.get(BackgroundJob, run.job_id)
            if job is None:
                raise EntityNotFoundError()
            return AnalysisRead(
                id=run.id,
                project_id=run.project_id,
                job_id=run.job_id,
                status=job.status,
                source_ids=run.source_ids,
                files_processed=run.files_processed,
                chunks_created=run.chunks_created,
                components_detected=run.components_detected,
                limitations=run.limitations,
                created_at=run.created_at,
            )

    async def list_runs(
        self, project_id: UUID, query: AnalysisQuery
    ) -> tuple[list[AnalysisRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            runs, total = await AnalysisRepository(session).runs(project_id, query)
            identifiers = [run.id for run in runs]
        return [await self.read(identifier) for identifier in identifiers], total

    async def list_chunks(
        self, project_id: UUID, query: ChunkQuery
    ) -> tuple[list[EvidenceRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            chunks, total = await AnalysisRepository(session).chunks(project_id, query)
            return [evidence_read(chunk) for chunk in chunks], total

    async def components(
        self, run_id: UUID, page: int, page_size: int
    ) -> tuple[list[dict[str, Any]], int]:
        async with self.database.session() as session:
            run = await AnalysisRepository(session).get(run_id)
            start = (page - 1) * page_size
            return run.file_results[start : start + page_size], len(run.file_results)

import asyncio
import hashlib
from uuid import UUID

from app.core.config import Settings
from app.core.constants import Role
from app.core.domain_errors import EntityNotFoundError, InputLimitError
from app.core.exceptions import PermissionDeniedError
from app.core.source_errors import JobConflictError
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, ExportRecord
from app.db.session import Database
from app.integrations.exports.base import CSVExportProvider, ExportProvider, JSONExportProvider
from app.repositories.audit_repository import AuditRepository
from app.repositories.export_repository import ExportRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.export import ExportQuery, ExportRead, ExportRequest
from app.schemas.identity import Identity
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.coverage_calculator import COVERAGE_VERSION
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class ExportService:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def start(
        self,
        project_id: UUID,
        payload: ExportRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "GENERATE_EXPORT", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                row = ExportRecord(
                    project_id=project_id,
                    job_id=job.id,
                    format=payload.format,
                    resource=payload.resource,
                    filters=payload.model_dump(mode="json"),
                    created_by=context.identity.id,
                )
                session.add(row)
                await session.flush()
                run_id = row.id
                job.payload = {**job.payload, "run_id": str(row.id)}
                await session.flush()
            result = WorkflowReceipt(
                run_id=run_id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        payload = ExportRequest.model_validate(job.payload["request"])
        await checkpoint(self.database, job.id, 20, "RENDERING_EXPORT")
        async with self.database.session() as session:
            project = await ProjectRepository(session).get(job.project_id)
            metadata = {
                "project_id": str(project.id),
                "project_name": project.name,
                "exported_at": utc_now().isoformat(),
                "filters": payload.model_dump(mode="json"),
                "coverage_version": COVERAGE_VERSION,
                "human_review_required": True,
            }
            records = await ExportRepository(session).records(
                job.project_id,
                payload,
                self.settings.export_max_records,
                self.settings.export_max_size_mb * 1024 * 1024,
            )
        provider: ExportProvider = (
            JSONExportProvider() if payload.format == "JSON" else CSVExportProvider()
        )
        content = await asyncio.to_thread(provider.render, metadata, records)
        if len(content.encode()) > self.settings.export_max_size_mb * 1024 * 1024:
            raise InputLimitError()
        await checkpoint(self.database, job.id, 90, "PERSISTING_EXPORT")
        async with self.database.transaction() as session:
            row = await ExportRepository(session).get(UUID(str(job.payload["run_id"])))
            row.content = content
            row.content_hash = hashlib.sha256(content.encode()).hexdigest()
            row.export_metadata = metadata
            AuditRepository(session).record(
                "EXPORT_GENERATED",
                "export",
                row.id,
                context,
                {"format": row.format, "resource": row.resource, "records": len(records)},
            )
        return JobStatus.SUCCEEDED

    async def read(self, identity: UUID) -> ExportRead:
        async with self.database.session() as session:
            row = await ExportRepository(session).get(identity)
            await ProjectRepository(session).get(row.project_id)
            job = await session.get(BackgroundJob, row.job_id)
            if job is None:
                raise EntityNotFoundError()
            return ExportRead(
                id=row.id,
                project_id=row.project_id,
                job_id=row.job_id,
                status=job.status.value,
                format=row.format,
                resource=row.resource,
                metadata=row.export_metadata,
                content_hash=row.content_hash,
                download_available=job.status == JobStatus.SUCCEEDED and row.content is not None,
                created_at=row.created_at,
            )

    async def list_exports(
        self, project_id: UUID, query: ExportQuery
    ) -> tuple[list[ExportRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            rows, total = await ExportRepository(session).list_exports(project_id, query)
            ids = [row.id for row in rows]
        return [await self.read(identity) for identity in ids], total

    async def download(self, identity: UUID, actor: Identity) -> tuple[str, str, str]:
        async with self.database.session() as session:
            row = await ExportRepository(session).get(identity)
            await ProjectRepository(session).get(row.project_id)
            if row.resource == "training_dataset" and not {Role.ADMIN, Role.TESTER}.intersection(
                actor.roles
            ):
                raise PermissionDeniedError()
            job = await session.get(BackgroundJob, row.job_id)
            if job is None or job.status != JobStatus.SUCCEEDED or row.content is None:
                raise JobConflictError()
            return (
                row.content,
                {"JSON": "application/json", "CSV": "text/csv", "JSONL": "application/x-ndjson"}[
                    row.format
                ],
                f"tip-{row.id}.{row.format.lower()}",
            )

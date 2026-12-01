from uuid import UUID

from app.core.domain_errors import EntityNotFoundError
from app.core.source_types import JobStatus
from app.db.models import BackgroundJob, CoverageRun
from app.db.session import Database
from app.repositories.audit_repository import AuditRepository
from app.repositories.coverage_repository import CoverageRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.coverage import CoverageFilters, CoverageMetrics, CoverageRead, UncoveredQuery
from app.schemas.requirement import RequirementRead
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.coverage_calculator import COVERAGE_VERSION, calculate_metrics
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class CoverageService:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def start(
        self,
        project_id: UUID,
        payload: CoverageFilters,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "CALCULATE_COVERAGE", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                run = CoverageRun(
                    project_id=project_id,
                    job_id=job.id,
                    filters=payload.model_dump(mode="json"),
                    coverage_version=COVERAGE_VERSION,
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
        await checkpoint(self.database, job.id, 30, "CALCULATING_CONFIRMED_COVERAGE")
        run_id = UUID(str(job.payload["run_id"]))
        filters = CoverageFilters.model_validate(job.payload["request"])
        async with self.database.transaction() as session:
            await ProjectRepository(session).get(job.project_id)
            requirements, mappings = await CoverageRepository(session).inputs(
                job.project_id, filters
            )
            metrics = calculate_metrics(requirements, mappings)
            run = await session.get(CoverageRun, run_id)
            if run is None:
                raise EntityNotFoundError()
            run.metrics = metrics.model_dump(mode="json")
            run.calculation_status = metrics.status
            run.approved_requirement_count = metrics.total_approved_requirements
            run.covered_requirement_count = metrics.covered_requirements
            AuditRepository(session).record(
                "COVERAGE_CALCULATED",
                "coverage_run",
                run.id,
                context,
                {
                    "approved": metrics.total_approved_requirements,
                    "covered": metrics.covered_requirements,
                    "coverage_version": COVERAGE_VERSION,
                },
            )
        return JobStatus.SUCCEEDED

    async def read_latest(self, project_id: UUID, filters: CoverageFilters) -> CoverageRead:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            run = await CoverageRepository(session).latest(project_id, filters)
            if run is None:
                raise EntityNotFoundError()
            return CoverageRead(
                id=run.id,
                project_id=run.project_id,
                job_id=run.job_id,
                calculated_at=run.updated_at,
                filters=CoverageFilters.model_validate(run.filters),
                metrics=CoverageMetrics.model_validate(run.metrics),
            )

    async def uncovered(
        self, project_id: UUID, query: UncoveredQuery
    ) -> tuple[list[RequirementRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            rows, total = await CoverageRepository(session).uncovered(project_id, query)
            repository = RequirementRepository(session)
            return [await repository.read(row) for row in rows], total

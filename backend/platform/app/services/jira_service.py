from uuid import UUID

from sqlalchemy import func, select

from app.core.config import Settings
from app.core.domain_errors import EntityNotFoundError
from app.core.exceptions import DomainError
from app.core.source_types import JobStatus
from app.db.models import BackgroundJob, JiraSyncRun
from app.db.session import Database
from app.integrations.jira.client import JiraReader
from app.integrations.jira.exceptions import JiraResponseError
from app.repositories.audit_repository import AuditRepository
from app.repositories.jira_repository import JiraRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.jira import JiraItemQuery, JiraItemRead, JiraSearchRequest, JiraSyncRead
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class JiraSyncService:
    def __init__(self, settings: Settings, database: Database, client: JiraReader) -> None:
        self.settings = settings
        self.database = database
        self.client = client

    async def start(
        self,
        project_id: UUID,
        payload: JiraSearchRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "SYNC_JIRA", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                run = JiraSyncRun(
                    project_id=project_id,
                    job_id=job.id,
                    jira_project_key=payload.project_key,
                    mode="live" if self.settings.jira_enabled else "mock",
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
        query = JiraSearchRequest.model_validate(job.payload["request"])
        run_id = UUID(str(job.payload["run_id"]))
        token: str | None = None
        seen: set[str] = set()
        count = 0
        rejected = 0
        try:
            for page_number in range(self.settings.jira_max_pages):
                await checkpoint(
                    self.database,
                    job.id,
                    min(95, 5 + page_number * 90 // self.settings.jira_max_pages),
                    "SYNCHRONIZING_JIRA",
                )
                page = await self.client.search(query, token)
                async with self.database.transaction() as session:
                    await ProjectRepository(session).get(job.project_id)
                    repository = JiraRepository(session)
                    for issue in page.issues:
                        if issue.project_key != query.project_key:
                            rejected += 1
                            continue
                        await repository.upsert(job.project_id, issue, context.identity.id)
                        count += 1
                    rejected += page.rejected_items
                    run = await session.get(JiraSyncRun, run_id)
                    if run is None:
                        raise EntityNotFoundError()
                    run.items_synced = count
                    run.rejected_items = rejected
                token = page.next_page_token
                if token is None:
                    break
                if token in seen:
                    raise JiraResponseError()
                seen.add(token)
            else:
                raise JiraResponseError()
        except DomainError as error:
            async with self.database.transaction() as session:
                run = await session.get(JiraSyncRun, run_id)
                if run is not None:
                    run.error_code = error.code
            if not count:
                raise
            return JobStatus.PARTIALLY_SUCCEEDED
        async with self.database.transaction() as session:
            AuditRepository(session).record(
                "JIRA_SYNCHRONIZED",
                "jira_sync_run",
                run_id,
                context,
                {"items": count, "rejected": rejected},
            )
        return JobStatus.PARTIALLY_SUCCEEDED if rejected else JobStatus.SUCCEEDED

    async def issues(
        self, project_id: UUID, query: JiraItemQuery
    ) -> tuple[list[JiraItemRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = JiraRepository(session)
            rows, total = await repository.list_items(project_id, query)
            return [await repository.read(row) for row in rows], total

    async def issue(self, project_id: UUID, key: str) -> JiraItemRead:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = JiraRepository(session)
            return await repository.read(await repository.get(project_id, key))

    async def runs(
        self, project_id: UUID, page: int, page_size: int
    ) -> tuple[list[JiraSyncRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            total = await session.scalar(
                select(func.count(JiraSyncRun.id)).where(JiraSyncRun.project_id == project_id)
            )
            rows = (
                await session.execute(
                    select(JiraSyncRun, BackgroundJob.status)
                    .join(BackgroundJob)
                    .where(JiraSyncRun.project_id == project_id)
                    .order_by(JiraSyncRun.created_at.desc(), JiraSyncRun.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
            return [
                JiraSyncRead(
                    id=run.id,
                    project_id=run.project_id,
                    job_id=run.job_id,
                    status=status.value,
                    jira_project_key=run.jira_project_key,
                    mode=run.mode,
                    items_synced=run.items_synced,
                    rejected_items=run.rejected_items,
                    error_code=run.error_code,
                    created_at=run.created_at,
                )
                for run, status in rows
            ], total or 0

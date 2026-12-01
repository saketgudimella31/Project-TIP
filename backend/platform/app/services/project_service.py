from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.exceptions import ProjectVersionConflictError
from app.db.models.project import Project
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.project import ProjectCreate, ProjectQuery, ProjectRead, ProjectUpdate
from app.services.context import OperationContext


class ProjectService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.projects = ProjectRepository(session)

    async def create(self, payload: ProjectCreate, context: OperationContext) -> ProjectRead:
        async with self.session.begin():
            await IdentityRepository(self.session).ensure(context.identity)
            project = await self.projects.add(
                Project(
                    name=payload.name,
                    description=payload.description,
                    created_by=context.identity.id,
                    updated_by=context.identity.id,
                )
            )
            AuditRepository(self.session).record(
                "PROJECT_CREATED", "project", project.id, context, {"version": project.version}
            )
        return ProjectRead.model_validate(project)

    async def get(self, project_id: UUID) -> ProjectRead:
        return ProjectRead.model_validate(await self.projects.get(project_id))

    async def list(self, query: ProjectQuery) -> tuple[list[ProjectRead], int]:
        projects, total = await self.projects.list(query)
        return [ProjectRead.model_validate(project) for project in projects], total

    async def update(
        self, project_id: UUID, payload: ProjectUpdate, context: OperationContext
    ) -> ProjectRead:
        try:
            async with self.session.begin():
                await IdentityRepository(self.session).ensure(context.identity)
                project = await self.projects.get(project_id)
                if project.version != payload.expected_version:
                    raise ProjectVersionConflictError()
                changes = payload.model_dump(exclude_unset=True, exclude={"expected_version"})
                for field, value in changes.items():
                    setattr(project, field, value)
                project.updated_by = context.identity.id
                await self.session.flush()
                AuditRepository(self.session).record(
                    "PROJECT_UPDATED",
                    "project",
                    project.id,
                    context,
                    {"version": project.version, "changed_fields": ",".join(sorted(changes))},
                )
        except StaleDataError:
            raise ProjectVersionConflictError() from None
        return ProjectRead.model_validate(project)

    async def archive(
        self, project_id: UUID, expected_version: int, context: OperationContext
    ) -> ProjectRead:
        try:
            async with self.session.begin():
                await IdentityRepository(self.session).ensure(context.identity)
                project = await self.projects.get(project_id)
                if project.version != expected_version:
                    raise ProjectVersionConflictError()
                project.archived = True
                project.updated_by = context.identity.id
                await self.session.flush()
                AuditRepository(self.session).record(
                    "PROJECT_ARCHIVED", "project", project.id, context, {"version": project.version}
                )
        except StaleDataError:
            raise ProjectVersionConflictError() from None
        return ProjectRead.model_validate(project)

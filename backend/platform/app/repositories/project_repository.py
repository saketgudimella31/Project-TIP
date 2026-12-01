from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ProjectNotFoundError
from app.db.models.project import Project
from app.schemas.project import ProjectQuery


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, project_id: UUID) -> Project:
        project = await self.session.get(Project, project_id)
        if project is None or project.archived:
            raise ProjectNotFoundError()
        return project

    async def add(self, project: Project) -> Project:
        self.session.add(project)
        await self.session.flush()
        return project

    async def list(self, query: ProjectQuery) -> tuple[list[Project], int]:
        filters = [Project.archived == query.archived]
        if query.search:
            filters.append(func.lower(Project.name).contains(query.search.lower(), autoescape=True))
        sort_column = {
            "name": Project.name,
            "created_at": Project.created_at,
            "updated_at": Project.updated_at,
        }[query.sort_by]
        order = sort_column.desc() if query.sort_order == "desc" else sort_column.asc()
        total = await self.session.scalar(select(func.count(Project.id)).where(*filters))
        statement = (
            select(Project)
            .where(*filters)
            .order_by(order, Project.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list((await self.session.scalars(statement)).all()), total or 0

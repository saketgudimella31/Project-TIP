from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError
from app.core.time import utc_now
from app.db.models.jira import JiraItem
from app.schemas.jira import JiraItemQuery, JiraItemRead, NormalizedJiraIssue


class JiraRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def upsert(
        self, project_id: UUID, issue: NormalizedJiraIssue, actor_id: UUID
    ) -> JiraItem:
        row = await self.session.scalar(
            select(JiraItem).where(
                JiraItem.project_id == project_id, JiraItem.issue_key == issue.issue_key
            )
        )
        data = issue.model_dump(mode="json")
        if row is None:
            row = JiraItem(
                project_id=project_id,
                issue_key=issue.issue_key,
                jira_project_key=issue.project_key,
                issue_type=issue.issue_type.value,
                summary=issue.summary,
                parent_key=issue.parent_key,
                data=data,
                created_by=actor_id,
                updated_by=actor_id,
                version=1,
            )
            self.session.add(row)
        elif row.data != data:
            row.data = data
            row.summary = issue.summary
            row.issue_type = issue.issue_type.value
            row.parent_key = issue.parent_key
            row.updated_by = actor_id
            row.version += 1
        row.last_synced_at = utc_now()
        await self.session.flush()
        return row

    async def get(self, project_id: UUID, key: str) -> JiraItem:
        row = await self.session.scalar(
            select(JiraItem).where(
                JiraItem.project_id == project_id,
                JiraItem.issue_key == key,
                JiraItem.archived.is_(False),
            )
        )
        if row is None:
            raise EntityNotFoundError()
        return row

    async def read(self, row: JiraItem) -> JiraItemRead:
        child_keys = list(
            (
                await self.session.scalars(
                    select(JiraItem.issue_key).where(
                        JiraItem.project_id == row.project_id,
                        JiraItem.parent_key == row.issue_key,
                        JiraItem.archived.is_(False),
                    )
                )
            ).all()
        )
        data = {**row.data, "child_keys": sorted(set(row.data.get("child_keys", []) + child_keys))}
        return JiraItemRead.model_validate(
            {
                **data,
                "id": row.id,
                "project_id": row.project_id,
                "version": row.version,
                "last_synced_at": row.last_synced_at,
            }
        )

    async def list_items(
        self, project_id: UUID, query: JiraItemQuery
    ) -> tuple[list[JiraItem], int]:
        filters = [JiraItem.project_id == project_id, JiraItem.archived.is_(False)]
        if query.issue_type is not None:
            filters.append(JiraItem.issue_type == query.issue_type.value)
        if query.jira_project_key:
            filters.append(JiraItem.jira_project_key == query.jira_project_key)
        if query.search:
            filters.append(
                func.lower(JiraItem.summary).contains(query.search.lower(), autoescape=True)
            )
        total = await self.session.scalar(select(func.count(JiraItem.id)).where(*filters))
        column = getattr(JiraItem, query.sort_by)
        order = column.desc() if query.sort_order == "desc" else column.asc()
        rows = await self.session.scalars(
            select(JiraItem)
            .where(*filters)
            .order_by(order, JiraItem.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.domain_errors import EntityNotFoundError
from app.core.quality_types import MappingStatus, TestCaseStatus
from app.core.requirement_types import RequirementStatus
from app.db.models import JiraItem, Requirement, RequirementMatch, TestCase, TraceabilityLink
from app.schemas.traceability import MappingQuery, MappingRead


def effective_mapping_status() -> ColumnElement[str]:
    stale = or_(
        Requirement.version != TraceabilityLink.requirement_version,
        TestCase.version != TraceabilityLink.test_case_version,
        Requirement.status != RequirementStatus.APPROVED,
        TestCase.status != TestCaseStatus.ACTIVE,
        Requirement.archived.is_(True),
        TestCase.archived.is_(True),
    )
    return case((stale, MappingStatus.STALE.value), else_=TraceabilityLink.approval_status)


class TraceabilityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, identity: UUID) -> TraceabilityLink:
        row = await self.session.get(TraceabilityLink, identity)
        if row is None:
            raise EntityNotFoundError()
        return row

    async def pair(self, requirement_id: UUID, test_case_id: UUID) -> TraceabilityLink | None:
        result = await self.session.scalars(
            select(TraceabilityLink).where(
                TraceabilityLink.requirement_id == requirement_id,
                TraceabilityLink.test_case_id == test_case_id,
            )
        )
        return result.one_or_none()

    async def view(self, row: TraceabilityLink) -> MappingRead:
        status = await self.session.scalar(
            select(effective_mapping_status())
            .select_from(TraceabilityLink)
            .join(Requirement)
            .join(TestCase)
            .where(TraceabilityLink.id == row.id)
        )
        return MappingRead.model_validate(row).model_copy(
            update={"approval_status": MappingStatus(status or "STALE")}
        )

    async def list_links(
        self, project_id: UUID, query: MappingQuery
    ) -> tuple[list[TraceabilityLink], int]:
        filters = [TraceabilityLink.project_id == project_id]
        if query.requirement_id:
            filters.append(TraceabilityLink.requirement_id == query.requirement_id)
        if query.test_case_id:
            filters.append(TraceabilityLink.test_case_id == query.test_case_id)
        if query.approval_status:
            filters.append(effective_mapping_status() == query.approval_status.value)
        statement = select(TraceabilityLink).join(Requirement).join(TestCase).where(*filters)
        total = await self.session.scalar(select(func.count()).select_from(statement.subquery()))
        column = getattr(TraceabilityLink, query.sort_by)
        rows = await self.session.scalars(
            statement.order_by(
                column.desc() if query.sort_order == "desc" else column.asc(), TraceabilityLink.id
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

    async def approved_jira_references(self, requirement_id: UUID, version: int) -> set[str]:
        return set(
            (
                await self.session.scalars(
                    select(JiraItem.issue_key)
                    .join(RequirementMatch, RequirementMatch.jira_item_id == JiraItem.id)
                    .where(
                        RequirementMatch.source_requirement_id == requirement_id,
                        RequirementMatch.source_version == version,
                        RequirementMatch.candidate_version == JiraItem.version,
                        RequirementMatch.review_status == "CONFIRMED",
                        JiraItem.archived.is_(False),
                    )
                )
            ).all()
        )

from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.domain_errors import EntityNotFoundError
from app.core.requirement_types import RequirementStatus
from app.db.models import JiraItem, Requirement, RequirementMatch
from app.schemas.comparison import MatchQuery, MatchRead, MatchReviewStatus


class ComparisonRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def candidates(
        self, project_id: UUID, limit: int, include_jira: bool
    ) -> tuple[list[Requirement], list[JiraItem]]:
        requirements = list(
            (
                await self.session.scalars(
                    select(Requirement)
                    .where(
                        Requirement.project_id == project_id,
                        Requirement.archived.is_(False),
                        Requirement.status.not_in(
                            [
                                RequirementStatus.REJECTED,
                                RequirementStatus.MERGED,
                                RequirementStatus.DUPLICATE,
                            ]
                        ),
                    )
                    .order_by(Requirement.id)
                    .limit(limit)
                )
            ).all()
        )
        jira = (
            list(
                (
                    await self.session.scalars(
                        select(JiraItem)
                        .where(JiraItem.project_id == project_id, JiraItem.archived.is_(False))
                        .order_by(JiraItem.id)
                        .limit(limit)
                    )
                ).all()
            )
            if include_jira
            else []
        )
        return requirements, jira

    async def get(self, match_id: UUID) -> RequirementMatch:
        row = await self.session.get(RequirementMatch, match_id)
        if row is None:
            raise EntityNotFoundError()
        return row

    async def view(self, row: RequirementMatch) -> MatchRead:
        source = await self.session.get(Requirement, row.source_requirement_id)
        candidate = (
            await self.session.get(Requirement, row.candidate_requirement_id)
            if row.candidate_requirement_id
            else await self.session.get(JiraItem, row.jira_item_id)
        )
        stale = (
            source is None
            or candidate is None
            or source.archived
            or candidate.archived
            or source.version != row.source_version
            or candidate.version != row.candidate_version
        )
        result = MatchRead.model_validate(row)
        return (
            result.model_copy(update={"review_status": MatchReviewStatus.STALE})
            if stale
            else result
        )

    async def add(self, row: RequirementMatch) -> None:
        existing = await self.session.scalar(
            select(RequirementMatch.id).where(
                RequirementMatch.deduplication_key == row.deduplication_key
            )
        )
        if existing is None:
            self.session.add(row)

    async def list_matches(
        self, project_id: UUID, query: MatchQuery
    ) -> tuple[list[RequirementMatch], int]:
        source = aliased(Requirement)
        candidate = aliased(Requirement)
        stale = or_(
            source.version != RequirementMatch.source_version,
            source.archived.is_(True),
            and_(
                RequirementMatch.candidate_requirement_id.is_not(None),
                or_(
                    candidate.version != RequirementMatch.candidate_version,
                    candidate.archived.is_(True),
                ),
            ),
            and_(
                RequirementMatch.jira_item_id.is_not(None),
                or_(
                    JiraItem.version != RequirementMatch.candidate_version,
                    JiraItem.archived.is_(True),
                ),
            ),
        )
        filters = [
            RequirementMatch.project_id == project_id,
            RequirementMatch.similarity_score >= query.minimum_score,
        ]
        if query.requirement_id:
            filters.append(RequirementMatch.source_requirement_id == query.requirement_id)
        if query.review_status == MatchReviewStatus.STALE:
            filters.append(stale)
        elif query.review_status:
            filters.extend([RequirementMatch.review_status == query.review_status.value, ~stale])
        statement = (
            select(RequirementMatch)
            .join(source, source.id == RequirementMatch.source_requirement_id)
            .outerjoin(candidate, candidate.id == RequirementMatch.candidate_requirement_id)
            .outerjoin(JiraItem, JiraItem.id == RequirementMatch.jira_item_id)
            .where(*filters)
        )
        total = await self.session.scalar(select(func.count()).select_from(statement.subquery()))
        column = getattr(RequirementMatch, query.sort_by)
        rows = await self.session.scalars(
            statement.order_by(
                column.desc() if query.sort_order == "desc" else column.asc(), RequirementMatch.id
            )
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

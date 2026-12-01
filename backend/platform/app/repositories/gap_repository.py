from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError
from app.core.requirement_types import RequirementStatus
from app.db.models import GapSuggestion, Requirement, TestCase, TraceabilityLink
from app.repositories.coverage_repository import confirmed_mapping_criteria
from app.schemas.assistance import GapQuery, GapRead


class GapRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, identity: UUID) -> GapSuggestion:
        row = await self.session.get(GapSuggestion, identity)
        if row is None:
            raise EntityNotFoundError()
        return row

    async def mapped_tests(self, requirement_id: UUID) -> list[TestCase]:
        rows = await self.session.scalars(
            select(TestCase)
            .select_from(TraceabilityLink)
            .join(Requirement)
            .join(TestCase)
            .where(TraceabilityLink.requirement_id == requirement_id, confirmed_mapping_criteria())
            .order_by(TestCase.id)
        )
        return list(rows.all())

    async def view(self, row: GapSuggestion) -> GapRead:
        requirement = await self.session.get(Requirement, row.requirement_id)
        tests = await self.mapped_tests(row.requirement_id)
        versions = {str(test.id): test.version for test in tests}
        stale = (
            requirement is None
            or requirement.archived
            or requirement.status != RequirementStatus.APPROVED
            or requirement.version != row.requirement_version
            or versions != row.mapped_test_versions
        )
        return GapRead.model_validate(
            {
                **row.content,
                **{
                    name: getattr(row, name)
                    for name in (
                        "id",
                        "project_id",
                        "requirement_version",
                        "mapped_test_versions",
                        "reviewer_id",
                        "reviewed_at",
                        "notes",
                        "model_identifier",
                        "model_version",
                        "prompt_version",
                        "generation_mode",
                        "version",
                        "created_at",
                    )
                },
                "review_status": "STALE" if stale else row.review_status,
            }
        )

    async def list_suggestions(
        self, project_id: UUID, query: GapQuery
    ) -> tuple[list[GapSuggestion], int]:
        filters = [GapSuggestion.project_id == project_id]
        if query.requirement_id:
            filters.append(GapSuggestion.requirement_id == query.requirement_id)
        if query.review_status:
            filters.append(GapSuggestion.review_status == query.review_status)
        total = await self.session.scalar(select(func.count(GapSuggestion.id)).where(*filters))
        order = (
            GapSuggestion.created_at.desc()
            if query.sort_order == "desc"
            else GapSuggestion.created_at.asc()
        )
        rows = await self.session.scalars(
            select(GapSuggestion)
            .where(*filters)
            .order_by(order, GapSuggestion.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

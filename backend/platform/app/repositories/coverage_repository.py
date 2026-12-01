from uuid import UUID

from sqlalchemy import and_, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.quality_types import AutomationStatus, MappingStatus, TestCaseStatus
from app.core.requirement_types import RequirementStatus
from app.db.models import CoverageRun, Requirement, TestCase, TestCaseStep, TraceabilityLink
from app.repositories.traceability_repository import effective_mapping_status
from app.schemas.coverage import CoverageFilters, UncoveredQuery
from app.services.coverage_calculator import MappingCoverageInput, RequirementCoverageInput


def confirmed_mapping_criteria() -> ColumnElement[bool]:
    has_steps = exists(select(TestCaseStep.id).where(TestCaseStep.test_case_id == TestCase.id))
    return and_(
        Requirement.status == RequirementStatus.APPROVED,
        Requirement.archived.is_(False),
        TestCase.status == TestCaseStatus.ACTIVE,
        TestCase.archived.is_(False),
        has_steps,
        TraceabilityLink.approval_status.in_([MappingStatus.APPROVED, MappingStatus.MANUAL]),
        TraceabilityLink.reviewer_id.is_not(None),
        TraceabilityLink.reviewed_at.is_not(None),
        TraceabilityLink.requirement_version == Requirement.version,
        TraceabilityLink.test_case_version == TestCase.version,
    )


def requirement_filters(project_id: UUID, filters: CoverageFilters) -> list[ColumnElement[bool]]:
    conditions = [Requirement.project_id == project_id, Requirement.archived.is_(False)]
    if filters.priority is not None:
        conditions.append(Requirement.priority == filters.priority)
    if filters.module is not None:
        conditions.append(Requirement.module == filters.module)
    if filters.source is not None:
        conditions.append(Requirement.generation_method == filters.source)
    return conditions


class CoverageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def inputs(
        self, project_id: UUID, filters: CoverageFilters
    ) -> tuple[list[RequirementCoverageInput], list[MappingCoverageInput]]:
        conditions = requirement_filters(project_id, filters)
        rows = (
            await self.session.execute(
                select(
                    Requirement.id,
                    Requirement.priority,
                    Requirement.module,
                    Requirement.generation_method,
                ).where(*conditions, Requirement.status == RequirementStatus.APPROVED)
            )
        ).all()
        requirements = [
            RequirementCoverageInput(identity, priority.value, module or "UNASSIGNED", source.value)
            for identity, priority, module, source in rows
        ]
        links = (
            await self.session.execute(
                select(
                    TraceabilityLink.requirement_id,
                    effective_mapping_status(),
                    confirmed_mapping_criteria(),
                    TestCase.automation_status,
                )
                .select_from(TraceabilityLink)
                .join(Requirement)
                .join(TestCase)
                .where(*conditions)
            )
        ).all()
        mappings = [
            MappingCoverageInput(
                identity, status, bool(confirmed), automation == AutomationStatus.AUTOMATED
            )
            for identity, status, confirmed, automation in links
        ]
        return requirements, mappings

    async def latest(self, project_id: UUID, filters: CoverageFilters) -> CoverageRun | None:
        candidates = await self.session.scalars(
            select(CoverageRun)
            .where(
                CoverageRun.project_id == project_id,
                CoverageRun.calculation_status.in_(["CALCULATED", "NOT_CALCULABLE"]),
            )
            .order_by(CoverageRun.created_at.desc(), CoverageRun.id)
        )
        expected = filters.model_dump(mode="json")
        return next((row for row in candidates if row.filters == expected), None)

    async def uncovered(
        self, project_id: UUID, query: UncoveredQuery
    ) -> tuple[list[Requirement], int]:
        covered = exists(
            select(TraceabilityLink.id)
            .join(TestCase, TraceabilityLink.test_case_id == TestCase.id)
            .where(TraceabilityLink.requirement_id == Requirement.id, confirmed_mapping_criteria())
            .correlate(Requirement)
        )
        conditions = [
            *requirement_filters(project_id, query),
            Requirement.status == RequirementStatus.APPROVED,
            ~covered,
        ]
        total = await self.session.scalar(select(func.count(Requirement.id)).where(*conditions))
        column = getattr(Requirement, query.sort_by)
        rows = await self.session.scalars(
            select(Requirement)
            .where(*conditions)
            .order_by(column.desc() if query.sort_order == "desc" else column.asc(), Requirement.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

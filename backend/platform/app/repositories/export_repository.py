import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError, InputLimitError
from app.db.models import ExportRecord, Requirement, TestCase, TraceabilityLink
from app.repositories.coverage_repository import CoverageRepository, requirement_filters
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.test_case_repository import TestCaseRepository
from app.repositories.traceability_repository import (
    TraceabilityRepository,
    effective_mapping_status,
)
from app.schemas.export import ExportQuery, ExportRequest


class ExportRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, identity: UUID) -> ExportRecord:
        row = await self.session.get(ExportRecord, identity)
        if row is None:
            raise EntityNotFoundError()
        return row

    async def records(
        self, project_id: UUID, request: ExportRequest, limit: int, max_bytes: int
    ) -> list[dict[str, object]]:
        if request.resource == "coverage":
            run = await CoverageRepository(self.session).latest(project_id, request.filters)
            if run is None:
                raise EntityNotFoundError()
            return [
                {
                    "coverage_run_id": str(run.id),
                    "calculated_at": run.updated_at.isoformat(),
                    **run.metrics,
                }
            ]
        statement: Select[Any]
        if request.resource == "requirements":
            conditions = requirement_filters(project_id, request.filters)
            if request.requirement_status:
                conditions.append(Requirement.status == request.requirement_status)
            statement = select(Requirement).where(*conditions).order_by(Requirement.id)
        elif request.resource == "test_cases":
            conditions = [TestCase.project_id == project_id, TestCase.archived.is_(False)]
            if request.filters.priority:
                conditions.append(TestCase.priority == request.filters.priority)
            if request.filters.module:
                conditions.append(TestCase.module == request.filters.module)
            if request.filters.source:
                conditions.append(TestCase.source_system == request.filters.source.value)
            statement = select(TestCase).where(*conditions).order_by(TestCase.id)
        else:
            conditions = requirement_filters(project_id, request.filters)
            if request.mapping_status:
                conditions.append(effective_mapping_status() == request.mapping_status.value)
            statement = (
                select(TraceabilityLink)
                .join(Requirement)
                .join(TestCase)
                .where(*conditions)
                .order_by(TraceabilityLink.id)
            )
        records: list[dict[str, object]] = []
        size = 0
        for offset in range(0, limit + 1, 25):
            rows = list(
                (
                    await self.session.scalars(
                        statement.offset(offset).limit(min(25, limit + 1 - offset))
                    )
                ).all()
            )
            for row in rows:
                view: BaseModel
                if isinstance(row, Requirement):
                    view = await RequirementRepository(self.session).read(row)
                elif isinstance(row, TestCase):
                    view = await TestCaseRepository(self.session).read(row)
                else:
                    view = await TraceabilityRepository(self.session).view(row)
                record = view.model_dump(mode="json")
                size += len(json.dumps(record).encode())
                if len(records) >= limit or size > max_bytes:
                    raise InputLimitError()
                records.append(record)
            if len(rows) < 25:
                break
        return records

    async def list_exports(
        self, project_id: UUID, query: ExportQuery
    ) -> tuple[list[ExportRecord], int]:
        conditions = [ExportRecord.project_id == project_id]
        if query.format:
            conditions.append(ExportRecord.format == query.format)
        if query.resource:
            conditions.append(ExportRecord.resource == query.resource)
        total = await self.session.scalar(select(func.count(ExportRecord.id)).where(*conditions))
        order = (
            ExportRecord.created_at.desc()
            if query.sort_order == "desc"
            else ExportRecord.created_at.asc()
        )
        rows = await self.session.scalars(
            select(ExportRecord)
            .where(*conditions)
            .order_by(order, ExportRecord.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

import hashlib
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError
from app.core.quality_errors import TestCaseVersionConflictError
from app.db.models.test_case import TestCase, TestCaseStep
from app.repositories.project_repository import ProjectRepository
from app.schemas.test_case import TestCaseContent, TestCaseQuery, TestCaseRead, TestStep


class TestCaseRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @staticmethod
    def reference_key(project_id: UUID, payload: TestCaseContent, identity: UUID) -> str:
        reference = payload.external_id or "internal:" + str(identity)
        return hashlib.sha256(
            f"{project_id}:{payload.source_system}:{reference}".encode()
        ).hexdigest()

    async def get(self, identity: UUID) -> TestCase:
        row = await self.session.get(TestCase, identity)
        if row is None or row.archived:
            raise EntityNotFoundError()
        await ProjectRepository(self.session).get(row.project_id)
        return row

    async def assign(self, row: TestCase, payload: TestCaseContent, actor_id: UUID) -> None:
        key = self.reference_key(row.project_id, payload, row.id)
        duplicate = await self.session.scalar(
            select(TestCase.id).where(TestCase.reference_key == key, TestCase.id != row.id)
        )
        if duplicate is not None:
            raise TestCaseVersionConflictError()
        for field, value in payload.model_dump(exclude={"steps", "requirement_references"}).items():
            setattr(row, field, value)
        row.requirement_references = [str(value) for value in payload.requirement_references]
        row.reference_key = key
        row.updated_by = actor_id
        await self.session.flush()
        await self.session.execute(delete(TestCaseStep).where(TestCaseStep.test_case_id == row.id))
        for number, step in enumerate(payload.steps, 1):
            self.session.add(
                TestCaseStep(
                    test_case_id=row.id,
                    step_number=number,
                    action=step.action,
                    expected_result=step.expected_result,
                )
            )
        await self.session.flush()

    async def create(self, project_id: UUID, payload: TestCaseContent, actor_id: UUID) -> TestCase:
        row = TestCase(id=uuid4(), project_id=project_id, created_by=actor_id, updated_by=actor_id)
        self.session.add(row)
        await self.assign(row, payload, actor_id)
        return row

    async def read(self, row: TestCase) -> TestCaseRead:
        steps = list(
            (
                await self.session.scalars(
                    select(TestCaseStep)
                    .where(TestCaseStep.test_case_id == row.id)
                    .order_by(TestCaseStep.step_number)
                )
            ).all()
        )
        return TestCaseRead.model_validate(
            {
                **{
                    name: getattr(row, name)
                    for name in TestCaseContent.model_fields
                    if name != "steps"
                },
                "steps": [
                    TestStep(action=step.action, expected_result=step.expected_result)
                    for step in steps
                ],
                "id": row.id,
                "project_id": row.project_id,
                "version": row.version,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
        )

    async def list_cases(
        self, project_id: UUID, query: TestCaseQuery
    ) -> tuple[list[TestCase], int]:
        filters = [TestCase.project_id == project_id, TestCase.archived.is_(False)]
        for field in ("status", "priority", "automation_status", "source_system", "module"):
            value = getattr(query, field)
            if value is not None:
                filters.append(getattr(TestCase, field) == value)
        if query.search:
            filters.append(
                func.lower(TestCase.title).contains(query.search.lower(), autoescape=True)
            )
        total = await self.session.scalar(select(func.count(TestCase.id)).where(*filters))
        column = getattr(TestCase, query.sort_by)
        rows = await self.session.scalars(
            select(TestCase)
            .where(*filters)
            .order_by(column.desc() if query.sort_order == "desc" else column.asc(), TestCase.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

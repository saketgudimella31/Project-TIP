from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.domain_errors import EntityNotFoundError
from app.db.models import Requirement, RequirementEvidence, RequirementReview, RequirementVersion
from app.repositories.project_repository import ProjectRepository
from app.schemas.requirement import RequirementQuery, RequirementRead


def requirement_read(row: Requirement, evidence_ids: list[UUID]) -> RequirementRead:
    return RequirementRead.model_validate(
        {
            **row.content,
            **{
                name: getattr(row, name)
                for name in (
                    "id",
                    "project_id",
                    "status",
                    "version",
                    "generation_method",
                    "model_identifier",
                    "model_version",
                    "prompt_version",
                    "generation_run_id",
                    "generated_at",
                    "reviewer_comments",
                    "reviewed_by",
                    "reviewed_at",
                    "created_at",
                    "updated_at",
                )
            },
            "evidence_chunk_ids": evidence_ids,
        }
    )


class RequirementRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, requirement_id: UUID) -> Requirement:
        row = await self.session.get(Requirement, requirement_id)
        if row is None or row.archived:
            raise EntityNotFoundError()
        await ProjectRepository(self.session).get(row.project_id)
        return row

    async def evidence_ids(self, row: Requirement) -> list[UUID]:
        return list(
            (
                await self.session.scalars(
                    select(RequirementEvidence.chunk_id)
                    .where(
                        RequirementEvidence.requirement_id == row.id,
                        RequirementEvidence.version == row.version,
                    )
                    .order_by(RequirementEvidence.chunk_id)
                )
            ).all()
        )

    async def read(self, row: Requirement) -> RequirementRead:
        return requirement_read(row, await self.evidence_ids(row))

    async def snapshot(
        self,
        row: Requirement,
        evidence_ids: list[UUID],
        actor_id: UUID,
        changed_fields: list[str],
        previous_status: str | None = None,
        action: str = "CREATE",
    ) -> RequirementRead:
        await self.session.flush()
        ids = sorted(set(evidence_ids), key=str)
        view = requirement_read(row, ids)
        self.session.add(
            RequirementVersion(
                requirement_id=row.id,
                version=row.version,
                snapshot=view.model_dump(mode="json"),
                changed_fields=changed_fields,
                created_by=actor_id,
            )
        )
        for chunk_id in ids:
            self.session.add(
                RequirementEvidence(
                    requirement_id=row.id,
                    version=row.version,
                    chunk_id=chunk_id,
                    created_by=actor_id,
                )
            )
        if previous_status is not None:
            self.session.add(
                RequirementReview(
                    requirement_id=row.id,
                    version=row.version,
                    action=action,
                    previous_status=previous_status,
                    new_status=row.status.value,
                    comments=row.reviewer_comments,
                    created_by=actor_id,
                )
            )
        await self.session.flush()
        return view

    async def list_requirements(
        self, project_id: UUID, query: RequirementQuery
    ) -> tuple[list[Requirement], int]:
        filters = [Requirement.project_id == project_id, Requirement.archived.is_(False)]
        for field, column in (
            ("status", Requirement.status),
            ("priority", Requirement.priority),
            ("source", Requirement.generation_method),
            ("module", Requirement.module),
        ):
            value = getattr(query, field)
            if value is not None:
                filters.append(column == value)
        if query.search:
            filters.append(
                func.lower(Requirement.title).contains(query.search.lower(), autoescape=True)
            )
        total = await self.session.scalar(select(func.count(Requirement.id)).where(*filters))
        order_column = getattr(Requirement, query.sort_by)
        order = order_column.desc() if query.sort_order == "desc" else order_column.asc()
        rows = await self.session.scalars(
            select(Requirement)
            .where(*filters)
            .order_by(order, Requirement.id)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return list(rows.all()), total or 0

    async def history(
        self, requirement_id: UUID, page: int, page_size: int, descending: bool
    ) -> tuple[list[RequirementVersion], int]:
        total = await self.session.scalar(
            select(func.count(RequirementVersion.id)).where(
                RequirementVersion.requirement_id == requirement_id
            )
        )
        order = (
            RequirementVersion.version.desc() if descending else RequirementVersion.version.asc()
        )
        rows = await self.session.scalars(
            select(RequirementVersion)
            .where(RequirementVersion.requirement_id == requirement_id)
            .order_by(order)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(rows.all()), total or 0

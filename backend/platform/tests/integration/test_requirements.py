from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.domain_errors import RequirementVersionConflictError
from app.core.requirement_types import RequirementStatus
from app.db.models import RequirementVersion
from app.db.session import Database
from app.schemas.identity import Identity
from app.schemas.requirement import (
    RequirementContent,
    RequirementCreate,
    RequirementReviewRequest,
    RequirementUpdate,
    VersionReference,
)
from app.services.context import OperationContext
from app.services.requirement_service import RequirementService


async def test_review_history_concurrency_and_merge_are_human_controlled(
    project_client: AsyncClient, database: Database
) -> None:
    project_id = UUID(
        (await project_client.post("/api/v1/projects", json={"name": "Requirements"})).json()[
            "data"
        ]["id"]
    )
    identity = Identity.model_validate((await project_client.get("/api/v1/auth/me")).json()["data"])
    context = OperationContext(identity, uuid4(), uuid4())
    async with database.session() as session:
        original = await RequirementService(session).create(
            project_id,
            RequirementCreate(
                title="Retrieve account", description="Retrieve the requested account."
            ),
            context,
        )
    assert original.status == RequirementStatus.PENDING_REVIEW
    async with database.session() as session:
        approved = await RequirementService(session).review(
            original.id,
            RequirementReviewRequest(
                expected_version=1, action="APPROVE", comments="Validated by tester."
            ),
            context,
        )
    assert approved.status == RequirementStatus.APPROVED and approved.version == 2
    async with database.session() as session:
        with pytest.raises(RequirementVersionConflictError):
            await RequirementService(session).review(
                original.id, RequirementReviewRequest(expected_version=1, action="REJECT"), context
            )
    async with database.session() as session:
        edited = await RequirementService(session).edit(
            original.id,
            RequirementUpdate(
                expected_version=2,
                content=RequirementContent(
                    title="Retrieve account", description="Retrieve the selected account."
                ),
            ),
            context,
        )
    assert edited.status == RequirementStatus.EDITED and edited.version == 3
    async with database.session() as session:
        other = await RequirementService(session).create(
            project_id,
            RequirementCreate(title="Account lookup", description="Lookup account details."),
            context,
        )
    async with database.session() as session:
        merged = await RequirementService(session).review(
            original.id,
            RequirementReviewRequest(
                expected_version=3,
                action="MERGE",
                merge_sources=[VersionReference(id=other.id, expected_version=1)],
                merged_content=RequirementContent(
                    title="Account retrieval", description="Retrieve the selected account details."
                ),
            ),
            context,
        )
    assert merged.status == RequirementStatus.EDITED
    async with database.session() as session:
        records = list(
            (
                await session.scalars(
                    select(RequirementVersion)
                    .where(RequirementVersion.requirement_id == original.id)
                    .order_by(RequirementVersion.version)
                )
            ).all()
        )
        assert [record.version for record in records] == [1, 2, 3, 4]
        assert records[1].snapshot["status"] == "APPROVED"
        records[0].snapshot = {"tampered": True}
        with pytest.raises(ValueError, match="append-only"):
            await session.flush()
        await session.rollback()

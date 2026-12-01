import hashlib
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.source_errors import SourceConflictError
from app.db.models.background_job import BackgroundJob
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.services.context import OperationContext


class WorkflowRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def enqueue(
        self,
        project_id: UUID,
        job_type: str,
        request: dict[str, Any],
        context: OperationContext,
        idempotency_key: UUID | None,
    ) -> tuple[BackgroundJob, bool]:
        await ProjectRepository(self.session).get(project_id)
        await IdentityRepository(self.session).ensure(context.identity)
        key = hashlib.sha256(
            f"{project_id}:{job_type}:{idempotency_key or uuid4()}".encode()
        ).hexdigest()
        existing = await self.session.scalar(
            select(BackgroundJob).where(BackgroundJob.deduplication_key == key)
        )
        if existing is not None:
            if existing.payload.get("request") != request:
                raise SourceConflictError()
            return existing, True
        job = BackgroundJob(
            project_id=project_id,
            job_type=job_type,
            deduplication_key=key,
            payload={"request": request},
            message="Waiting for background processing.",
            request_id=context.request_id,
            correlation_id=context.correlation_id,
            created_by=context.identity.id,
            updated_by=context.identity.id,
        )
        self.session.add(job)
        await self.session.flush()
        AuditRepository(self.session).record(
            "WORKFLOW_QUEUED", "job", job.id, context, {"job_type": job_type}
        )
        return job, False

import asyncio
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.domain_errors import InputLimitError, RequirementVersionConflictError
from app.core.quality_errors import InvalidTraceabilityTransitionError
from app.core.quality_types import MappingStatus, TestCaseStatus
from app.core.requirement_types import RequirementStatus
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, Requirement, TestCase, TraceabilityLink
from app.db.session import Database
from app.integrations.llm.embeddings import EmbeddingProvider
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.test_case_repository import TestCaseRepository
from app.repositories.traceability_repository import TraceabilityRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.source import JobRead
from app.schemas.traceability import (
    ManualMappingRequest,
    MappingQuery,
    MappingRead,
    MappingReviewRequest,
    TraceabilityRequest,
)
from app.schemas.workflow import WorkflowReceipt
from app.services.comparison_service import requirement_text
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.similarity import compare_text
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class TraceabilityService:
    def __init__(
        self, settings: Settings, database: Database, embeddings: EmbeddingProvider
    ) -> None:
        self.settings = settings
        self.database = database
        self.embeddings = embeddings

    async def start(
        self,
        project_id: UUID,
        payload: TraceabilityRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "SUGGEST_TRACEABILITY", payload.model_dump(mode="json"), context, key
            )
            result = WorkflowReceipt(
                run_id=job.id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        payload = TraceabilityRequest.model_validate(job.payload["request"])
        async with self.database.session() as session:
            requirement_filters = [
                Requirement.project_id == job.project_id,
                Requirement.status == RequirementStatus.APPROVED,
                Requirement.archived.is_(False),
            ]
            test_filters = [
                TestCase.project_id == job.project_id,
                TestCase.status == TestCaseStatus.ACTIVE,
                TestCase.archived.is_(False),
            ]
            if payload.requirement_ids:
                requirement_filters.append(Requirement.id.in_(payload.requirement_ids))
            if payload.test_case_ids:
                test_filters.append(TestCase.id.in_(payload.test_case_ids))
            requirements = list(
                (
                    await session.scalars(
                        select(Requirement)
                        .where(*requirement_filters)
                        .order_by(Requirement.id)
                        .limit(self.settings.comparison_max_items + 1)
                    )
                ).all()
            )
            cases = list(
                (
                    await session.scalars(
                        select(TestCase)
                        .where(*test_filters)
                        .order_by(TestCase.id)
                        .limit(self.settings.comparison_max_items + 1)
                    )
                ).all()
            )
            case_views = [await TestCaseRepository(session).read(row) for row in cases]
        if len(requirements) + len(cases) > self.settings.comparison_max_items:
            raise InputLimitError()
        if (
            payload.requirement_ids
            and {row.id for row in requirements} != set(payload.requirement_ids)
        ) or (payload.test_case_ids and {row.id for row in cases} != set(payload.test_case_ids)):
            raise InvalidTraceabilityTransitionError()
        if not requirements or not cases:
            return JobStatus.SUCCEEDED
        texts = [requirement_text(row)[:12000] for row in requirements] + [
            (
                case.title
                + "\n"
                + case.objective
                + "\n"
                + "\n".join(step.action + " " + step.expected_result for step in case.steps)
            )[:12000]
            for case in case_views
        ]
        vectors = await self.embeddings.embed(texts)
        metadata = self.embeddings.metadata
        for index, requirement in enumerate(requirements):
            await checkpoint(
                self.database,
                job.id,
                min(95, 5 + index * 90 // len(requirements)),
                "SUGGESTING_TRACEABILITY",
            )
            async with self.database.transaction() as session:
                repository = TraceabilityRepository(session)
                jira_refs = await repository.approved_jira_references(
                    requirement.id, requirement.version
                )
                for case_index, case in enumerate(cases):
                    existing = await repository.pair(requirement.id, case.id)
                    if (
                        existing is not None
                        and existing.requirement_version == requirement.version
                        and existing.test_case_version == case.version
                    ):
                        continue
                    score = await asyncio.to_thread(
                        compare_text,
                        texts[index],
                        texts[len(requirements) + case_index],
                        vectors[index],
                        vectors[len(requirements) + case_index],
                    )
                    method, confidence = score.method, score.score
                    if str(requirement.id) in case.requirement_references:
                        method, confidence = "EXTERNAL_REFERENCE", 1.0
                    elif case.jira_reference and case.jira_reference in jira_refs:
                        method, confidence = "SHARED_JIRA_RELATIONSHIP", 1.0
                    if confidence < self.settings.traceability_threshold:
                        continue
                    row = existing or TraceabilityLink(
                        project_id=job.project_id,
                        requirement_id=requirement.id,
                        test_case_id=case.id,
                        created_by=context.identity.id,
                    )
                    row.mapping_method = method
                    row.similarity_score = confidence
                    row.mapping_evidence = {
                        "requirement_version": requirement.version,
                        "test_case_version": case.version,
                        "token_score": score.token_score,
                        "embedding_score": score.semantic_score,
                        "provider_mode": metadata.mode,
                        "human_review_required": True,
                    }
                    row.ai_suggested = True
                    row.approval_status = MappingStatus.SUGGESTED
                    row.requirement_version = requirement.version
                    row.test_case_version = case.version
                    row.model_identifier = metadata.model_identifier
                    row.model_version = metadata.model_version
                    row.reviewer_id = None
                    row.reviewed_at = None
                    row.notes = "Suggested mapping; not confirmed coverage."
                    row.updated_by = context.identity.id
                    if existing is None:
                        session.add(row)
                await session.flush()
        return JobStatus.SUCCEEDED

    async def manual(
        self, project_id: UUID, payload: ManualMappingRequest, context: OperationContext
    ) -> MappingRead:
        try:
            async with self.database.transaction() as session:
                await IdentityRepository(session).ensure(context.identity)
                requirement = await RequirementRepository(session).get(payload.requirement_id)
                case = await TestCaseRepository(session).get(payload.test_case_id)
                if (
                    requirement.project_id != project_id
                    or case.project_id != project_id
                    or requirement.status != RequirementStatus.APPROVED
                    or case.status != TestCaseStatus.ACTIVE
                    or requirement.version != payload.requirement_version
                    or case.version != payload.test_case_version
                ):
                    raise InvalidTraceabilityTransitionError()
                repository = TraceabilityRepository(session)
                if await repository.pair(requirement.id, case.id) is not None:
                    raise InvalidTraceabilityTransitionError()
                row = TraceabilityLink(
                    project_id=project_id,
                    requirement_id=requirement.id,
                    test_case_id=case.id,
                    mapping_method="MANUAL",
                    similarity_score=None,
                    mapping_evidence={"decision": "Tester explicitly created this mapping."},
                    ai_suggested=False,
                    approval_status=MappingStatus.MANUAL,
                    reviewer_id=context.identity.id,
                    reviewed_at=utc_now(),
                    notes=PatternSecretRedactor().redact(payload.notes).text,
                    requirement_version=requirement.version,
                    test_case_version=case.version,
                    created_by=context.identity.id,
                    updated_by=context.identity.id,
                )
                session.add(row)
                await session.flush()
                AuditRepository(session).record(
                    "MAPPING_MANUALLY_CREATED", "traceability", row.id, context
                )
                return await repository.view(row)
        except (IntegrityError, StaleDataError):
            raise InvalidTraceabilityTransitionError() from None

    async def list_links(
        self, project_id: UUID, query: MappingQuery
    ) -> tuple[list[MappingRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = TraceabilityRepository(session)
            rows, total = await repository.list_links(project_id, query)
            return [await repository.view(row) for row in rows], total

    async def review(
        self, identity: UUID, payload: MappingReviewRequest, context: OperationContext
    ) -> MappingRead:
        try:
            async with self.database.transaction() as session:
                repository = TraceabilityRepository(session)
                row = await repository.get(identity)
                await ProjectRepository(session).get(row.project_id)
                await IdentityRepository(session).ensure(context.identity)
                if row.version != payload.expected_version:
                    raise RequirementVersionConflictError()
                if (await repository.view(row)).approval_status == MappingStatus.STALE:
                    raise InvalidTraceabilityTransitionError()
                row.approval_status = (
                    MappingStatus.APPROVED
                    if payload.decision == "APPROVE"
                    else MappingStatus.REJECTED
                )
                row.reviewer_id = context.identity.id
                row.updated_by = context.identity.id
                row.reviewed_at = utc_now()
                row.notes = PatternSecretRedactor().redact(payload.notes).text
                await session.flush()
                AuditRepository(session).record(
                    "MAPPING_REVIEWED",
                    "traceability",
                    row.id,
                    context,
                    {"decision": payload.decision, "version": row.version},
                )
                return await repository.view(row)
        except StaleDataError:
            raise RequirementVersionConflictError() from None

import json
import re
from typing import Any
from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.domain_errors import (
    InputLimitError,
    InvalidReviewTransitionError,
    LLMResponseValidationError,
    RequirementVersionConflictError,
)
from app.core.requirement_types import RequirementStatus
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, GapSuggestion
from app.db.session import Database
from app.integrations.llm.base import LLMProvider
from app.integrations.llm.structured_output import validated_generation
from app.prompts.coverage_gaps import PROMPT_VERSION, SYSTEM_INSTRUCTION
from app.repositories.audit_repository import AuditRepository
from app.repositories.gap_repository import GapRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.test_case_repository import TestCaseRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.assistance import (
    GapCandidate,
    GapOutput,
    GapQuery,
    GapRead,
    GapRequest,
    GapReviewRequest,
)
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


def redact_object(value: Any) -> Any:
    if isinstance(value, str):
        return PatternSecretRedactor().redact(value).text
    if isinstance(value, list):
        return [redact_object(item) for item in value]
    if isinstance(value, dict):
        return {
            key: "[REDACTED]"
            if re.search(
                r"(?i)(?:password|passwd|api[_-]?key|access[_-]?token|auth[_-]?token|"
                r"client[_-]?secret|secret[_-]?key|private[_-]?key|connection[_-]?string|"
                r"authorization|token|secret)$",
                str(key),
            )
            else redact_object(item)
            for key, item in value.items()
        }
    return value


class GapSuggestionService:
    def __init__(self, settings: Settings, database: Database, provider: LLMProvider) -> None:
        self.settings = settings
        self.database = database
        self.provider = provider

    async def start(
        self,
        project_id: UUID,
        payload: GapRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            row = await RequirementRepository(session).get(payload.requirement_id)
            if (
                row.project_id != project_id
                or row.status != RequirementStatus.APPROVED
                or row.version != payload.expected_requirement_version
            ):
                raise InvalidReviewTransitionError()
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "SUGGEST_COVERAGE_GAPS", payload.model_dump(mode="json"), context, key
            )
            result = WorkflowReceipt(
                run_id=job.id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        request = GapRequest.model_validate(job.payload["request"])
        async with self.database.session() as session:
            requirement = await RequirementRepository(session).get(request.requirement_id)
            if (
                requirement.status != RequirementStatus.APPROVED
                or requirement.version != request.expected_requirement_version
            ):
                raise InvalidReviewTransitionError()
            tests = await GapRepository(session).mapped_tests(requirement.id)
            test_views = [await TestCaseRepository(session).read(test) for test in tests]
            versions = {str(test.id): test.version for test in tests}
            payload = {
                "requirement": {
                    **requirement.content,
                    "id": str(requirement.id),
                    "version": requirement.version,
                },
                "test_cases": [test.model_dump(mode="json") for test in test_views],
            }
        payload = redact_object(payload)
        if len(json.dumps(payload).encode()) // 4 > self.settings.llm_max_input_tokens:
            raise InputLimitError()
        allowed_tests = {test.id for test in tests}

        def validate_evidence(output: GapOutput) -> None:
            if any(
                candidate.requirement_id != requirement.id
                or not set(candidate.cited_test_case_ids).issubset(allowed_tests)
                for candidate in output.suggestions
            ):
                raise LLMResponseValidationError()

        await checkpoint(self.database, job.id, 30, "SUGGESTING_EVIDENCED_GAPS")
        output, _ = await validated_generation(
            self.provider,
            GapOutput,
            SYSTEM_INSTRUCTION,
            payload,
            "coverage_gaps",
            validate_evidence,
        )
        await checkpoint(self.database, job.id, 80, "PERSISTING_GAP_SUGGESTIONS")
        metadata = self.provider.metadata
        async with self.database.transaction() as session:
            for candidate in output.suggestions:
                safe = GapCandidate.model_validate(redact_object(candidate.model_dump(mode="json")))
                session.add(
                    GapSuggestion(
                        project_id=job.project_id,
                        requirement_id=requirement.id,
                        job_id=job.id,
                        requirement_version=requirement.version,
                        mapped_test_versions=versions,
                        content=safe.model_dump(mode="json"),
                        model_identifier=metadata.model_identifier,
                        model_version=metadata.model_version,
                        prompt_version=PROMPT_VERSION,
                        generation_mode=metadata.mode,
                        created_by=context.identity.id,
                        updated_by=context.identity.id,
                    )
                )
            AuditRepository(session).record(
                "GAP_SUGGESTIONS_GENERATED",
                "job",
                job.id,
                context,
                {"count": len(output.suggestions), "coverage_credit": False},
            )
        return JobStatus.SUCCEEDED

    async def list_suggestions(
        self, project_id: UUID, query: GapQuery
    ) -> tuple[list[GapRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = GapRepository(session)
            rows, total = await repository.list_suggestions(project_id, query)
            return [await repository.view(row) for row in rows], total

    async def review(
        self, identity: UUID, payload: GapReviewRequest, context: OperationContext
    ) -> GapRead:
        try:
            async with self.database.transaction() as session:
                repository = GapRepository(session)
                row = await repository.get(identity)
                await ProjectRepository(session).get(row.project_id)
                await IdentityRepository(session).ensure(context.identity)
                if row.version != payload.expected_version:
                    raise RequirementVersionConflictError()
                if (await repository.view(row)).review_status == "STALE":
                    raise InvalidReviewTransitionError()
                row.review_status = "APPROVED" if payload.decision == "APPROVE" else "REJECTED"
                row.reviewer_id = context.identity.id
                row.reviewed_at = utc_now()
                row.updated_by = context.identity.id
                row.notes = PatternSecretRedactor().redact(payload.notes).text
                await session.flush()
                AuditRepository(session).record(
                    "GAP_SUGGESTION_REVIEWED",
                    "gap_suggestion",
                    row.id,
                    context,
                    {"decision": payload.decision, "coverage_credit": False},
                )
                return await repository.view(row)
        except StaleDataError:
            raise RequirementVersionConflictError() from None

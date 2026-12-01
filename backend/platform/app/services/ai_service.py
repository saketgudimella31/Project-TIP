import json
from uuid import UUID

from app.core.config import Settings
from app.core.domain_errors import EntityNotFoundError, InputLimitError, LLMResponseValidationError
from app.core.requirement_types import GenerationMethod, ReviewAction
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import AIGenerationRun, BackgroundJob, Requirement
from app.db.session import Database
from app.integrations.llm.base import LLMProvider
from app.integrations.llm.structured_output import validated_generation
from app.prompts.requirement_generation import PROMPT_VERSION, SYSTEM_INSTRUCTION
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.requirement import (
    GeneratedRequirements,
    GenerateRequirementsRequest,
    RegenerateRequirementRequest,
    RequirementContent,
    RequirementReviewRequest,
)
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.requirement_service import RequirementService, sanitized_content
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class AIService:
    def __init__(self, settings: Settings, database: Database, provider: LLMProvider) -> None:
        self.settings = settings
        self.database = database
        self.provider = provider

    async def start(
        self,
        project_id: UUID,
        payload: GenerateRequirementsRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            await AnalysisRepository(session).selected_chunks(project_id, payload.chunk_ids)
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "GENERATE_REQUIREMENTS", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                metadata = self.provider.metadata
                run = AIGenerationRun(
                    project_id=project_id,
                    job_id=job.id,
                    chunk_ids=[str(value) for value in payload.chunk_ids],
                    model_identifier=metadata.model_identifier,
                    model_version=metadata.model_version,
                    prompt_version=PROMPT_VERSION,
                    generation_method="MOCK" if metadata.mode == "mock" else "AI",
                    created_by=context.identity.id,
                )
                session.add(run)
                await session.flush()
                run_id = run.id
                job.payload = {**job.payload, "run_id": str(run.id)}
                await session.flush()
            result = WorkflowReceipt(
                run_id=run_id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def regenerate(
        self,
        requirement_id: UUID,
        payload: RegenerateRequirementRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            repository = RequirementRepository(session)
            row = await repository.get(requirement_id)
            chunk_ids = payload.chunk_ids or await repository.evidence_ids(row)
            if not chunk_ids:
                raise InputLimitError()
            await AnalysisRepository(session).selected_chunks(row.project_id, chunk_ids)
            job, duplicate = await WorkflowRepository(session).enqueue(
                row.project_id,
                "GENERATE_REQUIREMENTS",
                {
                    "regenerate": str(row.id),
                    "expected_version": payload.expected_version,
                    "chunk_ids": [str(value) for value in chunk_ids],
                },
                context,
                key,
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                await RequirementService(session).apply_review(
                    row,
                    RequirementReviewRequest(
                        expected_version=payload.expected_version,
                        action=ReviewAction.REGENERATE,
                        comments=payload.comments,
                    ),
                    context,
                )
                metadata = self.provider.metadata
                run = AIGenerationRun(
                    project_id=row.project_id,
                    job_id=job.id,
                    chunk_ids=[str(value) for value in chunk_ids],
                    model_identifier=metadata.model_identifier,
                    model_version=metadata.model_version,
                    prompt_version=PROMPT_VERSION,
                    generation_method="MOCK" if metadata.mode == "mock" else "AI",
                    regenerated_requirement_id=row.id,
                    created_by=context.identity.id,
                )
                session.add(run)
                await session.flush()
                run_id = run.id
                job.payload = {**job.payload, "run_id": str(run.id)}
                await session.flush()
            result = WorkflowReceipt(
                run_id=run_id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        run_id = UUID(str(job.payload["run_id"]))
        async with self.database.session() as session:
            run = await session.get(AIGenerationRun, run_id)
            if run is None:
                raise EntityNotFoundError()
            chunks = await AnalysisRepository(session).selected_chunks(
                job.project_id, [UUID(value) for value in run.chunk_ids]
            )
        redactor = PatternSecretRedactor()
        payload = {
            "evidence": [
                {
                    "id": str(chunk.id),
                    "relative_path": chunk.relative_path,
                    "start_line": chunk.start_line,
                    "end_line": chunk.end_line,
                    "component_type": chunk.component_type,
                    "related_symbol": chunk.related_symbol,
                    "related_endpoint": chunk.related_endpoint,
                    "parent_module": chunk.parent_module,
                    "content": redactor.redact(chunk.content).text,
                }
                for chunk in chunks
            ]
        }
        estimate = (len(json.dumps(payload).encode()) + len(SYSTEM_INSTRUCTION.encode()) + 3) // 4
        if estimate > self.settings.llm_max_input_tokens:
            raise InputLimitError()
        allowed = {chunk.id for chunk in chunks}

        def validate_evidence(output: GeneratedRequirements) -> None:
            if any(
                not set(item.evidence_chunk_ids).issubset(allowed) for item in output.requirements
            ):
                raise LLMResponseValidationError()

        await checkpoint(self.database, job.id, 20, "GENERATING_REQUIREMENTS")
        try:
            output, failures = await validated_generation(
                self.provider,
                GeneratedRequirements,
                SYSTEM_INSTRUCTION,
                payload,
                "requirements",
                validate_evidence,
            )
        except LLMResponseValidationError:
            async with self.database.transaction() as session:
                failed = await session.get(AIGenerationRun, run_id)
                if failed is not None:
                    failed.validation_failures = 2
            raise
        await checkpoint(self.database, job.id, 80, "PERSISTING_CANDIDATES")
        async with self.database.transaction() as session:
            current = await session.get(AIGenerationRun, run_id)
            if current is None:
                raise EntityNotFoundError()
            repository = RequirementRepository(session)
            for candidate in output.requirements:
                content = sanitized_content(
                    RequirementContent.model_validate(
                        candidate.model_dump(exclude={"evidence_chunk_ids"})
                    )
                )
                row = Requirement(
                    project_id=job.project_id,
                    generation_method=GenerationMethod(current.generation_method),
                    generation_run_id=current.id,
                    model_identifier=current.model_identifier,
                    model_version=current.model_version,
                    prompt_version=current.prompt_version,
                    generated_at=utc_now(),
                    original_output={
                        **content.model_dump(mode="json"),
                        "evidence_chunk_ids": [
                            str(value) for value in candidate.evidence_chunk_ids
                        ],
                    },
                    created_by=context.identity.id,
                    updated_by=context.identity.id,
                )
                RequirementService.assign_content(row, content)
                session.add(row)
                await repository.snapshot(
                    row,
                    candidate.evidence_chunk_ids,
                    context.identity.id,
                    list(RequirementContent.model_fields),
                )
            current.requirements_created = len(output.requirements)
            current.validation_failures = failures
            AuditRepository(session).record(
                "REQUIREMENTS_GENERATED",
                "generation_run",
                current.id,
                context,
                {"count": current.requirements_created, "model_version": current.model_version},
            )
        return JobStatus.SUCCEEDED

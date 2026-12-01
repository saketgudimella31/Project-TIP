import asyncio
import hashlib
from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.domain_errors import (
    InputLimitError,
    InvalidReviewTransitionError,
    RequirementVersionConflictError,
)
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, JiraItem, Requirement, RequirementMatch
from app.db.session import Database
from app.integrations.llm.embeddings import EmbeddingProvider
from app.repositories.audit_repository import AuditRepository
from app.repositories.comparison_repository import ComparisonRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.comparison import (
    ComparisonRequest,
    MatchQuery,
    MatchRead,
    MatchReviewRequest,
    MatchReviewStatus,
)
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.similarity import classify, compare_text
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


def requirement_text(row: Requirement) -> str:
    return row.title + "\n" + str(row.content.get("description", ""))


class ComparisonService:
    def __init__(
        self, settings: Settings, database: Database, embeddings: EmbeddingProvider
    ) -> None:
        self.settings = settings
        self.database = database
        self.embeddings = embeddings

    async def start(
        self,
        project_id: UUID,
        payload: ComparisonRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "COMPARE_REQUIREMENTS", payload.model_dump(mode="json"), context, key
            )
            result = WorkflowReceipt(
                run_id=job.id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        payload = ComparisonRequest.model_validate(job.payload["request"])
        async with self.database.session() as session:
            requirements, jira_items = await ComparisonRepository(session).candidates(
                job.project_id, self.settings.comparison_max_items + 1, payload.include_jira
            )
        if len(requirements) + len(jira_items) > self.settings.comparison_max_items:
            raise InputLimitError()
        roots = [
            row
            for row in requirements
            if not payload.requirement_ids or row.id in payload.requirement_ids
        ]
        if payload.requirement_ids and {row.id for row in roots} != set(payload.requirement_ids):
            raise InputLimitError()
        candidates: list[Requirement | JiraItem] = [*requirements, *jira_items]
        if not roots or not candidates:
            return JobStatus.SUCCEEDED
        redactor = PatternSecretRedactor()
        texts = [
            redactor.redact(
                requirement_text(row)
                if isinstance(row, Requirement)
                else row.summary + "\n" + str(row.data.get("description", ""))
            ).text[:12000]
            for row in candidates
        ]
        vectors = await self.embeddings.embed(texts)
        indices = {row.id: index for index, row in enumerate(candidates)}
        metadata = self.embeddings.metadata
        seen: set[str] = set()
        for index, source in enumerate(roots):
            await checkpoint(
                self.database,
                job.id,
                min(95, 5 + index * 90 // len(roots)),
                "COMPARING_REQUIREMENTS",
            )
            source_index = indices[source.id]
            async with self.database.transaction() as session:
                repository = ComparisonRepository(session)
                for candidate in candidates:
                    if candidate.id == source.id:
                        continue
                    pair = sorted(
                        [(str(source.id), source.version), (str(candidate.id), candidate.version)]
                    )
                    key = hashlib.sha256(f"{job.project_id}:{pair}".encode()).hexdigest()
                    if key in seen:
                        continue
                    seen.add(key)
                    candidate_index = indices[candidate.id]
                    score = await asyncio.to_thread(
                        compare_text,
                        texts[source_index],
                        texts[candidate_index],
                        vectors[source_index],
                        vectors[candidate_index],
                    )
                    decision = classify(
                        score.score,
                        self.settings.duplicate_high_threshold,
                        self.settings.duplicate_review_threshold,
                    )
                    if decision == "NO_SUGGESTION":
                        continue
                    await repository.add(
                        RequirementMatch(
                            project_id=job.project_id,
                            source_requirement_id=source.id,
                            candidate_requirement_id=candidate.id
                            if isinstance(candidate, Requirement)
                            else None,
                            jira_item_id=candidate.id if isinstance(candidate, JiraItem) else None,
                            comparison_source="JIRA"
                            if isinstance(candidate, JiraItem)
                            else candidate.generation_method.value,
                            match_method=score.method,
                            similarity_score=score.score,
                            explanation=(
                                f"Token overlap={score.token_score:.3f}; "
                                f"embedding cosine={score.semantic_score:.3f}. "
                                f"Provider mode={metadata.mode}. "
                                "Title/description excerpt comparison; human review required."
                            ),
                            suggested_decision=decision,
                            source_version=source.version,
                            candidate_version=candidate.version,
                            model_identifier=metadata.model_identifier,
                            model_version=metadata.model_version,
                            deduplication_key=key,
                            created_by=context.identity.id,
                            updated_by=context.identity.id,
                        )
                    )
                await session.flush()
        return JobStatus.SUCCEEDED

    async def list_matches(
        self, project_id: UUID, query: MatchQuery
    ) -> tuple[list[MatchRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = ComparisonRepository(session)
            rows, total = await repository.list_matches(project_id, query)
            return [await repository.view(row) for row in rows], total

    async def review(
        self, match_id: UUID, payload: MatchReviewRequest, context: OperationContext
    ) -> MatchRead:
        try:
            async with self.database.transaction() as session:
                repository = ComparisonRepository(session)
                row = await repository.get(match_id)
                await ProjectRepository(session).get(row.project_id)
                await IdentityRepository(session).ensure(context.identity)
                if row.version != payload.expected_version:
                    raise RequirementVersionConflictError()
                if (await repository.view(row)).review_status == MatchReviewStatus.STALE:
                    raise InvalidReviewTransitionError()
                row.review_status = "CONFIRMED" if payload.decision == "CONFIRM" else "REJECTED"
                row.reviewer_decision = payload.decision
                row.reviewer_id = context.identity.id
                row.updated_by = context.identity.id
                row.reviewed_at = utc_now()
                row.notes = PatternSecretRedactor().redact(payload.notes).text
                await session.flush()
                AuditRepository(session).record(
                    "REQUIREMENT_MATCH_REVIEWED",
                    "requirement_match",
                    row.id,
                    context,
                    {"decision": payload.decision},
                )
                return await repository.view(row)
        except StaleDataError:
            raise RequirementVersionConflictError() from None

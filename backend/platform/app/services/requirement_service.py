from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.domain_errors import (
    InvalidEvidenceError,
    InvalidReviewTransitionError,
    RequirementVersionConflictError,
)
from app.core.requirement_types import GenerationMethod, RequirementStatus, ReviewAction
from app.core.time import utc_now
from app.db.models import Requirement
from app.repositories.analysis_repository import AnalysisRepository, evidence_read
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.requirement_repository import RequirementRepository
from app.schemas.analysis import EvidenceRead
from app.schemas.requirement import (
    RequirementContent,
    RequirementCreate,
    RequirementQuery,
    RequirementRead,
    RequirementReviewRequest,
    RequirementUpdate,
)
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from tip.utils.text_sanitizer import sanitize_generated_text


def sanitized_content(content: RequirementContent) -> RequirementContent:
    redactor = PatternSecretRedactor()

    def clean(value: Any) -> Any:
        if isinstance(value, str):
            return sanitize_generated_text(redactor.redact(value).text)
        if isinstance(value, list):
            return [clean(item) for item in value]
        if isinstance(value, dict):
            return {key: clean(item) for key, item in value.items()}
        return value

    return RequirementContent.model_validate(clean(content.model_dump(mode="json")))


class RequirementService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = RequirementRepository(session)

    @staticmethod
    def check_version(row: Requirement, expected: int) -> None:
        if row.version != expected:
            raise RequirementVersionConflictError()

    @staticmethod
    def assign_content(row: Requirement, content: RequirementContent) -> None:
        row.content = content.model_dump(mode="json")
        row.title = content.title
        row.priority = content.priority
        row.module = content.related_module

    async def create(
        self, project_id: UUID, payload: RequirementCreate, context: OperationContext
    ) -> RequirementRead:
        async with self.session.begin():
            await ProjectRepository(self.session).get(project_id)
            await IdentityRepository(self.session).ensure(context.identity)
            await AnalysisRepository(self.session).selected_chunks(
                project_id, payload.evidence_chunk_ids
            )
            content = sanitized_content(
                RequirementContent.model_validate(
                    payload.model_dump(exclude={"evidence_chunk_ids", "generation_method"})
                )
            )
            row = Requirement(
                project_id=project_id,
                generation_method=GenerationMethod(payload.generation_method),
                created_by=context.identity.id,
                updated_by=context.identity.id,
            )
            self.assign_content(row, content)
            self.session.add(row)
            result = await self.repository.snapshot(
                row,
                payload.evidence_chunk_ids,
                context.identity.id,
                list(RequirementContent.model_fields),
            )
            AuditRepository(self.session).record(
                "REQUIREMENT_CREATED", "requirement", row.id, context, {"version": row.version}
            )
        return result

    async def read(self, requirement_id: UUID) -> RequirementRead:
        return await self.repository.read(await self.repository.get(requirement_id))

    async def list_requirements(
        self, project_id: UUID, query: RequirementQuery
    ) -> tuple[list[RequirementRead], int]:
        await ProjectRepository(self.session).get(project_id)
        rows, total = await self.repository.list_requirements(project_id, query)
        return [await self.repository.read(row) for row in rows], total

    async def edit(
        self, requirement_id: UUID, payload: RequirementUpdate, context: OperationContext
    ) -> RequirementRead:
        try:
            async with self.session.begin():
                await IdentityRepository(self.session).ensure(context.identity)
                row = await self.repository.get(requirement_id)
                self.check_version(row, payload.expected_version)
                if row.status in {RequirementStatus.MERGED, RequirementStatus.DUPLICATE}:
                    raise InvalidReviewTransitionError()
                evidence = await self.repository.evidence_ids(row)
                content = sanitized_content(payload.content)
                changed = [
                    name
                    for name, value in content.model_dump(mode="json").items()
                    if row.content.get(name) != value
                ]
                previous = row.status.value
                self.assign_content(row, content)
                row.status = RequirementStatus.EDITED
                row.version += 1
                row.updated_by = context.identity.id
                row.reviewed_by = context.identity.id
                row.reviewed_at = utc_now()
                row.reviewer_comments = PatternSecretRedactor().redact(payload.comments).text
                result = await self.repository.snapshot(
                    row, evidence, context.identity.id, [*changed, "status"], previous, "EDIT"
                )
                AuditRepository(self.session).record(
                    "REQUIREMENT_EDITED", "requirement", row.id, context, {"version": row.version}
                )
            return result
        except StaleDataError:
            raise RequirementVersionConflictError() from None

    async def apply_review(
        self, row: Requirement, payload: RequirementReviewRequest, context: OperationContext
    ) -> RequirementRead:
        self.check_version(row, payload.expected_version)
        if row.status in {RequirementStatus.MERGED, RequirementStatus.DUPLICATE}:
            raise InvalidReviewTransitionError()
        evidence = await self.repository.evidence_ids(row)
        previous = row.status.value
        editable = {
            RequirementStatus.GENERATED,
            RequirementStatus.PENDING_REVIEW,
            RequirementStatus.EDITED,
        }
        if payload.action == ReviewAction.APPROVE:
            if row.status not in editable:
                raise InvalidReviewTransitionError()
            target = RequirementStatus.APPROVED
        elif payload.action == ReviewAction.REJECT:
            if row.status == RequirementStatus.REJECTED:
                raise InvalidReviewTransitionError()
            target = RequirementStatus.REJECTED
        elif payload.action == ReviewAction.SUBMIT:
            if row.status == RequirementStatus.APPROVED:
                raise InvalidReviewTransitionError()
            target = RequirementStatus.PENDING_REVIEW
        elif payload.action == ReviewAction.REGENERATE:
            target = RequirementStatus.REQUIRES_REGENERATION
        elif payload.action == ReviewAction.DUPLICATE:
            original = (
                await self.repository.get(payload.duplicate_of_id)
                if payload.duplicate_of_id
                else None
            )
            if original is None or original.id == row.id or original.project_id != row.project_id:
                raise InvalidEvidenceError()
            row.duplicate_of_id = original.id
            target = RequirementStatus.DUPLICATE
        else:
            if payload.merged_content is None or len(
                {item.id for item in payload.merge_sources}
            ) != len(payload.merge_sources):
                raise InvalidReviewTransitionError()
            for reference in payload.merge_sources:
                source = await self.repository.get(reference.id)
                if (
                    source.id == row.id
                    or source.project_id != row.project_id
                    or source.status in {RequirementStatus.MERGED, RequirementStatus.DUPLICATE}
                ):
                    raise InvalidReviewTransitionError()
                self.check_version(source, reference.expected_version)
                source_evidence = await self.repository.evidence_ids(source)
                evidence.extend(source_evidence)
                prior = source.status.value
                source.status = RequirementStatus.MERGED
                source.merged_into_id = row.id
                source.version += 1
                source.updated_by = context.identity.id
                source.reviewed_by = context.identity.id
                source.reviewed_at = utc_now()
                source.reviewer_comments = PatternSecretRedactor().redact(payload.comments).text
                await self.repository.snapshot(
                    source,
                    source_evidence,
                    context.identity.id,
                    ["status", "merged_into_id"],
                    prior,
                    "MERGE",
                )
            self.assign_content(row, sanitized_content(payload.merged_content))
            target = RequirementStatus.EDITED
        row.status = target
        row.version += 1
        row.updated_by = context.identity.id
        row.reviewed_by = context.identity.id
        row.reviewed_at = utc_now()
        row.reviewer_comments = PatternSecretRedactor().redact(payload.comments).text
        result = await self.repository.snapshot(
            row,
            evidence,
            context.identity.id,
            [
                "status",
                "reviewer_comments",
                *(["content"] if payload.action == ReviewAction.MERGE else []),
            ],
            previous,
            payload.action.value,
        )
        AuditRepository(self.session).record(
            "REQUIREMENT_REVIEWED",
            "requirement",
            row.id,
            context,
            {"action": payload.action.value, "version": row.version},
        )
        return result

    async def review(
        self, requirement_id: UUID, payload: RequirementReviewRequest, context: OperationContext
    ) -> RequirementRead:
        try:
            async with self.session.begin():
                await IdentityRepository(self.session).ensure(context.identity)
                return await self.apply_review(
                    await self.repository.get(requirement_id), payload, context
                )
        except StaleDataError:
            raise RequirementVersionConflictError() from None

    async def evidence(
        self, requirement_id: UUID, page: int, page_size: int
    ) -> tuple[list[EvidenceRead], int]:
        row = await self.repository.get(requirement_id)
        ids = await self.repository.evidence_ids(row)
        start = (page - 1) * page_size
        chunks = await AnalysisRepository(self.session).selected_chunks(
            row.project_id, ids[start : start + page_size]
        )
        return [evidence_read(chunk) for chunk in chunks], len(ids)

    async def history(
        self, requirement_id: UUID, page: int, page_size: int, descending: bool
    ) -> tuple[list[dict[str, Any]], int]:
        await self.repository.get(requirement_id)
        records, total = await self.repository.history(requirement_id, page, page_size, descending)
        return [
            {
                "id": str(record.id),
                "version": record.version,
                "snapshot": record.snapshot,
                "changed_fields": record.changed_fields,
                "reviewer_id": str(record.created_by),
                "created_at": record.created_at.isoformat(),
            }
            for record in records
        ], total

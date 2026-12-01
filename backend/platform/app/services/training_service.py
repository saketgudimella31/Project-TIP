import asyncio
import hashlib
import json
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.domain_errors import (
    EntityNotFoundError,
    InputLimitError,
    InvalidReviewTransitionError,
    RequirementVersionConflictError,
)
from app.core.quality_types import MappingStatus
from app.core.source_types import JobStatus
from app.core.time import utc_now
from app.db.models import BackgroundJob, ExportRecord, TrainingDatasetRecord
from app.db.session import Database
from app.repositories.analysis_repository import AnalysisRepository, evidence_read
from app.repositories.audit_repository import AuditRepository
from app.repositories.gap_repository import GapRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.requirement_repository import RequirementRepository
from app.repositories.traceability_repository import TraceabilityRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.assistance import (
    DatasetExportRequest,
    TrainingQuery,
    TrainingRecordCreate,
    TrainingRecordRead,
    TrainingReviewRequest,
)
from app.schemas.source import JobRead
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import PatternSecretRedactor
from app.services.gap_service import redact_object
from app.services.workflow_service import checkpoint
from app.training.dataset import CuratedDatasetValidator, JSONLDatasetExportProvider
from app.workers.in_process import BackgroundJobRunner


class TrainingDataService:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def create(
        self, project_id: UUID, payload: TrainingRecordCreate, context: OperationContext
    ) -> TrainingRecordRead:
        try:
            async with self.database.transaction() as session:
                await ProjectRepository(session).get(project_id)
                await IdentityRepository(session).ensure(context.identity)
                input_evidence: dict[str, Any]
                if payload.source_kind == "REQUIREMENT":
                    repository = RequirementRepository(session)
                    source = await repository.get(payload.source_id)
                    if (
                        source.project_id != project_id
                        or source.version != payload.source_version
                        or source.reviewed_by is None
                    ):
                        raise InvalidReviewTransitionError()
                    evidence_ids = await repository.evidence_ids(source)
                    chunks = await AnalysisRepository(session).selected_chunks(
                        project_id, evidence_ids
                    )
                    input_evidence = {
                        "chunks": [
                            evidence_read(chunk).model_dump(mode="json") for chunk in chunks
                        ],
                        "generation_method": source.generation_method.value,
                        "model_identifier": source.model_identifier,
                        "model_version": source.model_version,
                        "prompt_version": source.prompt_version,
                    }
                    original = source.original_output or source.content
                    corrected = {
                        "content": source.content,
                        "review_status": source.status.value,
                        "reviewer_comments": source.reviewer_comments,
                    }
                elif payload.source_kind == "TRACEABILITY":
                    mapping = await TraceabilityRepository(session).get(payload.source_id)
                    view = await TraceabilityRepository(session).view(mapping)
                    if (
                        mapping.project_id != project_id
                        or mapping.version != payload.source_version
                        or view.approval_status
                        not in {
                            MappingStatus.APPROVED,
                            MappingStatus.REJECTED,
                            MappingStatus.MANUAL,
                        }
                    ):
                        raise InvalidReviewTransitionError()
                    input_evidence = mapping.mapping_evidence
                    original = {
                        "mapping_method": mapping.mapping_method,
                        "ai_suggested": mapping.ai_suggested,
                        "similarity_score": mapping.similarity_score,
                    }
                    corrected = view.model_dump(mode="json")
                else:
                    suggestion = await GapRepository(session).get(payload.source_id)
                    gap = await GapRepository(session).view(suggestion)
                    if (
                        suggestion.project_id != project_id
                        or suggestion.version != payload.source_version
                        or gap.review_status not in {"APPROVED", "REJECTED"}
                    ):
                        raise InvalidReviewTransitionError()
                    input_evidence = {
                        "requirement_id": str(suggestion.requirement_id),
                        "requirement_version": suggestion.requirement_version,
                        "test_case_versions": suggestion.mapped_test_versions,
                        "model_version": suggestion.model_version,
                        "prompt_version": suggestion.prompt_version,
                    }
                    original = suggestion.content
                    corrected = gap.model_dump(mode="json")
                corrected = (
                    payload.corrected_output if payload.corrected_output is not None else corrected
                )
                bundle = redact_object(
                    {"input": input_evidence, "original": original, "corrected": corrected}
                )
                if len(json.dumps(bundle).encode()) > 1024 * 1024:
                    raise InputLimitError()
                key = hashlib.sha256(
                    f"{project_id}:{payload.source_kind}:{payload.source_id}:{payload.source_version}:{payload.dataset_version}".encode()
                ).hexdigest()
                row = TrainingDatasetRecord(
                    project_id=project_id,
                    source_kind=payload.source_kind,
                    source_id=payload.source_id,
                    source_version=payload.source_version,
                    input_evidence=bundle["input"],
                    original_output=bundle["original"],
                    corrected_output=bundle["corrected"],
                    dataset_version=payload.dataset_version,
                    notes=PatternSecretRedactor().redact(payload.notes).text,
                    deduplication_key=key,
                    created_by=context.identity.id,
                    updated_by=context.identity.id,
                )
                session.add(row)
                await session.flush()
                AuditRepository(session).record(
                    "TRAINING_RECORD_CURATED",
                    "training_record",
                    row.id,
                    context,
                    {"dataset_version": row.dataset_version, "approved": False},
                )
                return TrainingRecordRead.model_validate(row)
        except IntegrityError:
            raise InvalidReviewTransitionError() from None

    async def review(
        self, identity: UUID, payload: TrainingReviewRequest, context: OperationContext
    ) -> TrainingRecordRead:
        try:
            async with self.database.transaction() as session:
                row = await session.get(TrainingDatasetRecord, identity)
                if row is None:
                    raise EntityNotFoundError()
                await ProjectRepository(session).get(row.project_id)
                await IdentityRepository(session).ensure(context.identity)
                if row.version != payload.expected_version:
                    raise RequirementVersionConflictError()
                if payload.decision == "APPROVE" and not (
                    payload.quality_confirmed and payload.redaction_confirmed
                ):
                    raise InvalidReviewTransitionError()
                row.reviewer_approved = payload.decision == "APPROVE"
                row.data_quality_status = "APPROVED" if row.reviewer_approved else "REJECTED"
                row.redaction_status = (
                    "REVIEWED" if payload.redaction_confirmed else "REVIEW_REQUIRED"
                )
                row.reviewer_id = context.identity.id
                row.reviewed_at = utc_now()
                row.updated_by = context.identity.id
                row.notes = PatternSecretRedactor().redact(payload.notes).text
                await session.flush()
                AuditRepository(session).record(
                    "TRAINING_RECORD_REVIEWED",
                    "training_record",
                    row.id,
                    context,
                    {"decision": payload.decision, "version": row.version},
                )
                return TrainingRecordRead.model_validate(row)
        except StaleDataError:
            raise RequirementVersionConflictError() from None

    async def list_records(
        self, project_id: UUID, query: TrainingQuery
    ) -> tuple[list[TrainingRecordRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            filters = [TrainingDatasetRecord.project_id == project_id]
            for field in ("dataset_version", "data_quality_status", "source_kind"):
                value = getattr(query, field)
                if value:
                    filters.append(getattr(TrainingDatasetRecord, field) == value)
            total = await session.scalar(
                select(func.count(TrainingDatasetRecord.id)).where(*filters)
            )
            order = (
                TrainingDatasetRecord.created_at.desc()
                if query.sort_order == "desc"
                else TrainingDatasetRecord.created_at.asc()
            )
            rows = await session.scalars(
                select(TrainingDatasetRecord)
                .where(*filters)
                .order_by(order, TrainingDatasetRecord.id)
                .offset((query.page - 1) * query.page_size)
                .limit(query.page_size)
            )
            return [TrainingRecordRead.model_validate(row) for row in rows], total or 0

    async def start_export(
        self,
        project_id: UUID,
        payload: DatasetExportRequest,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "EXPORT_TRAINING_DATASET", payload.model_dump(mode="json"), context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                row = ExportRecord(
                    project_id=project_id,
                    job_id=job.id,
                    format="JSONL",
                    resource="training_dataset",
                    filters=payload.model_dump(mode="json"),
                    created_by=context.identity.id,
                )
                session.add(row)
                await session.flush()
                run_id = row.id
                job.payload = {**job.payload, "run_id": str(row.id)}
                await session.flush()
            result = WorkflowReceipt(
                run_id=run_id, job=JobRead.model_validate(job), duplicate=duplicate
            )
        await runner.submit(job.id)
        return result

    async def execute_export(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        request = DatasetExportRequest.model_validate(job.payload["request"])
        await checkpoint(self.database, job.id, 30, "VALIDATING_CURATED_DATASET")
        async with self.database.transaction() as session:
            project = await ProjectRepository(session).get(job.project_id)
            rows = list(
                (
                    await session.scalars(
                        select(TrainingDatasetRecord)
                        .where(
                            TrainingDatasetRecord.project_id == job.project_id,
                            TrainingDatasetRecord.dataset_version == request.dataset_version,
                            TrainingDatasetRecord.reviewer_approved.is_(True),
                            TrainingDatasetRecord.data_quality_status == "APPROVED",
                            TrainingDatasetRecord.redaction_status == "REVIEWED",
                        )
                        .order_by(TrainingDatasetRecord.id)
                        .limit(self.settings.export_max_records + 1)
                    )
                ).all()
            )
            records = [
                TrainingRecordRead.model_validate(row).model_dump(mode="json") for row in rows
            ]
            if len(
                records
            ) > self.settings.export_max_records or CuratedDatasetValidator().validate(records):
                raise InvalidReviewTransitionError()
            content = await asyncio.to_thread(
                JSONLDatasetExportProvider().render, request.dataset_version, records
            )
            if len(content.encode()) > self.settings.export_max_size_mb * 1024 * 1024:
                raise InputLimitError()
            export = await session.get(ExportRecord, UUID(str(job.payload["run_id"])))
            if export is None:
                raise EntityNotFoundError()
            export.content = content
            export.content_hash = hashlib.sha256(content.encode()).hexdigest()
            export.export_metadata = {
                "project_id": str(project.id),
                "project_name": project.name,
                "exported_at": utc_now().isoformat(),
                "dataset_version": request.dataset_version,
                "record_count": len(records),
                "reviewed_snapshot": True,
                "training_executed": False,
            }
            for row in rows:
                row.export_status = "EXPORTED"
            AuditRepository(session).record(
                "TRAINING_DATASET_EXPORTED",
                "export",
                export.id,
                context,
                {"records": len(records), "training_executed": False},
            )
        return JobStatus.SUCCEEDED

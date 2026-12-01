import asyncio
import hashlib
from uuid import UUID

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.core.config import Settings
from app.core.domain_errors import EntityNotFoundError, InputLimitError
from app.core.quality_errors import TestCaseImportError, TestCaseVersionConflictError
from app.core.source_errors import UnsupportedFileTypeError
from app.core.source_types import JobStatus
from app.db.models import BackgroundJob
from app.db.models.test_case import TestCase, TestCaseImportRun
from app.db.session import Database
from app.repositories.audit_repository import AuditRepository
from app.repositories.identity_repository import IdentityRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.test_case_repository import TestCaseRepository
from app.repositories.workflow_repository import WorkflowRepository
from app.schemas.source import JobRead
from app.schemas.test_case import (
    ImportIssue,
    ImportReport,
    TestCaseContent,
    TestCaseImport,
    TestCaseQuery,
    TestCaseRead,
    TestCaseUpdate,
)
from app.schemas.workflow import WorkflowReceipt
from app.services.context import OperationContext
from app.services.file_security import normalize_path
from app.services.test_case_import import parse_csv, parse_excel, redact_test_case
from app.services.workflow_service import checkpoint
from app.workers.in_process import BackgroundJobRunner


class TestCaseService:
    def __init__(self, settings: Settings, database: Database) -> None:
        self.settings = settings
        self.database = database

    async def create(
        self, project_id: UUID, payload: TestCaseContent, context: OperationContext
    ) -> TestCaseRead:
        try:
            async with self.database.transaction() as session:
                await ProjectRepository(session).get(project_id)
                await IdentityRepository(session).ensure(context.identity)
                repository = TestCaseRepository(session)
                row = await repository.create(
                    project_id, redact_test_case(payload), context.identity.id
                )
                AuditRepository(session).record(
                    "TEST_CASE_CREATED", "test_case", row.id, context, {"version": row.version}
                )
                return await repository.read(row)
        except IntegrityError:
            raise TestCaseVersionConflictError() from None

    async def update(
        self, identity: UUID, payload: TestCaseUpdate, context: OperationContext
    ) -> TestCaseRead:
        try:
            async with self.database.transaction() as session:
                await IdentityRepository(session).ensure(context.identity)
                repository = TestCaseRepository(session)
                row = await repository.get(identity)
                if row.version != payload.expected_version:
                    raise TestCaseVersionConflictError()
                row.version += 1
                await repository.assign(row, redact_test_case(payload.content), context.identity.id)
                AuditRepository(session).record(
                    "TEST_CASE_UPDATED", "test_case", row.id, context, {"version": row.version}
                )
                return await repository.read(row)
        except (IntegrityError, StaleDataError):
            raise TestCaseVersionConflictError() from None

    async def read(self, identity: UUID) -> TestCaseRead:
        async with self.database.session() as session:
            repository = TestCaseRepository(session)
            return await repository.read(await repository.get(identity))

    async def list_cases(
        self, project_id: UUID, query: TestCaseQuery
    ) -> tuple[list[TestCaseRead], int]:
        async with self.database.session() as session:
            await ProjectRepository(session).get(project_id)
            repository = TestCaseRepository(session)
            rows, total = await repository.list_cases(project_id, query)
            return [await repository.read(row) for row in rows], total

    async def import_file(
        self,
        project_id: UUID,
        upload: UploadFile,
        context: OperationContext,
        key: UUID | None,
        runner: BackgroundJobRunner,
    ) -> WorkflowReceipt:
        filename = normalize_path(upload.filename or "test-cases.csv")
        try:
            if not filename.lower().endswith((".csv", ".xlsx")):
                raise UnsupportedFileTypeError()
            content = await upload.read(5 * 1024 * 1024 + 1)
            if len(content) > 5 * 1024 * 1024:
                raise InputLimitError()
            parser = parse_excel if filename.lower().endswith(".xlsx") else parse_csv
            parsed = await asyncio.to_thread(
                parser, content, self.settings.test_case_import_max_rows
            )
        finally:
            await upload.close()
        request = {
            "file_hash": hashlib.sha256(content).hexdigest(),
            "parsed": parsed.model_dump(mode="json"),
        }
        async with self.database.transaction() as session:
            job, duplicate = await WorkflowRepository(session).enqueue(
                project_id, "IMPORT_TEST_CASES", request, context, key
            )
            if duplicate:
                run_id = UUID(str(job.payload["run_id"]))
            else:
                run = TestCaseImportRun(
                    project_id=project_id,
                    job_id=job.id,
                    issues=[issue.model_dump() for issue in parsed.issues],
                    rejected=len(parsed.issues),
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

    async def execute_import(self, job: BackgroundJob, context: OperationContext) -> JobStatus:
        request = job.payload["request"]
        if not isinstance(request, dict):
            raise TestCaseImportError()
        parsed = TestCaseImport.model_validate(request["parsed"])
        run_id = UUID(str(job.payload["run_id"]))
        for index, content in enumerate(parsed.records):
            await checkpoint(
                self.database,
                job.id,
                min(95, 5 + index * 90 // len(parsed.records)),
                "IMPORTING_TEST_CASES",
            )
            async with self.database.transaction() as session:
                await ProjectRepository(session).get(job.project_id)
                run = await session.get(TestCaseImportRun, run_id)
                if run is None:
                    raise EntityNotFoundError()
                duplicate = None
                if content.external_id:
                    duplicate = await session.scalar(
                        select(TestCase.id).where(
                            TestCase.project_id == job.project_id,
                            TestCase.source_system == content.source_system,
                            TestCase.external_id == content.external_id,
                        )
                    )
                if duplicate is not None:
                    run.duplicates += 1
                    continue
                row = await TestCaseRepository(session).create(
                    job.project_id, content, context.identity.id
                )
                run.created += 1
                AuditRepository(session).record(
                    "TEST_CASE_IMPORTED", "test_case", row.id, context, {"import_id": str(run_id)}
                )
        async with self.database.session() as session:
            run = await session.get(TestCaseImportRun, run_id)
            if run is None or not (run.created or run.duplicates):
                raise TestCaseImportError()
            return JobStatus.PARTIALLY_SUCCEEDED if run.rejected else JobStatus.SUCCEEDED

    async def import_report(self, identity: UUID) -> ImportReport:
        async with self.database.session() as session:
            run = await session.get(TestCaseImportRun, identity)
            if run is None:
                raise EntityNotFoundError()
            await ProjectRepository(session).get(run.project_id)
            return ImportReport(
                id=run.id,
                project_id=run.project_id,
                created=run.created,
                duplicates=run.duplicates,
                rejected=run.rejected,
                issues=[ImportIssue.model_validate(issue) for issue in run.issues],
                created_at=run.created_at,
            )

from collections.abc import AsyncIterator, Callable
from typing import Annotated, cast
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.constants import Role
from app.core.exceptions import PermissionDeniedError
from app.core.security import AuthenticationProvider
from app.db.session import Database
from app.schemas.identity import Identity
from app.services.ai_service import AIService
from app.services.comparison_service import ComparisonService
from app.services.context import OperationContext
from app.services.coverage_service import CoverageService
from app.services.export_service import ExportService
from app.services.gap_service import GapSuggestionService
from app.services.health_service import HealthService
from app.services.jira_service import JiraSyncService
from app.services.job_service import JobService
from app.services.repository_source_service import RepositorySourceService
from app.services.requirement_service import RequirementService
from app.services.source_analysis_service import SourceAnalysisService
from app.services.source_service import SourceService
from app.services.test_case_service import TestCaseService
from app.services.traceability_service import TraceabilityService
from app.services.training_service import TrainingDataService
from app.services.upload_storage import UploadStorage
from app.workers.in_process import InProcessJobRunner


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_database(request: Request) -> Database:
    return cast(Database, request.app.state.database)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with get_database(request).session() as session:
        yield session


async def get_current_user(request: Request) -> Identity:
    provider = cast(AuthenticationProvider, request.app.state.authentication_provider)
    return await provider.authenticate(request)


CurrentUser = Annotated[Identity, Depends(get_current_user)]
SessionDependency = Annotated[AsyncSession, Depends(get_session)]


def require_roles(*roles: Role) -> Callable[[Identity], Identity]:
    def authorize(identity: CurrentUser) -> Identity:
        if Role.ADMIN not in identity.roles and not set(roles).intersection(identity.roles):
            raise PermissionDeniedError()
        return identity

    return authorize


def get_health_service(request: Request) -> HealthService:
    return HealthService(get_settings(request), get_database(request))


HealthServiceDependency = Annotated[HealthService, Depends(get_health_service)]


def get_operation_context(request: Request, identity: CurrentUser) -> OperationContext:
    return OperationContext(
        identity=identity,
        request_id=UUID(request.state.request_id),
        correlation_id=UUID(request.state.correlation_id),
    )


OperationContextDependency = Annotated[OperationContext, Depends(get_operation_context)]


def get_source_service(request: Request, session: SessionDependency) -> SourceService:
    return SourceService(
        session,
        get_settings(request),
        cast(UploadStorage, request.app.state.upload_storage),
        cast(InProcessJobRunner, request.app.state.job_runner),
    )


def get_job_service(request: Request) -> JobService:
    return JobService(
        get_database(request),
        cast(InProcessJobRunner, request.app.state.job_runner),
        cast(UploadStorage, request.app.state.upload_storage),
    )


SourceServiceDependency = Annotated[SourceService, Depends(get_source_service)]
JobServiceDependency = Annotated[JobService, Depends(get_job_service)]


def get_repository_service(request: Request) -> RepositorySourceService:
    return cast(RepositorySourceService, request.app.state.repository_service)


RepositoryServiceDependency = Annotated[RepositorySourceService, Depends(get_repository_service)]


def get_analysis_service(request: Request) -> SourceAnalysisService:
    return cast(SourceAnalysisService, request.app.state.analysis_service)


def get_ai_service(request: Request) -> AIService:
    return cast(AIService, request.app.state.ai_service)


def get_requirement_service(session: SessionDependency) -> RequirementService:
    return RequirementService(session)


def get_job_runner(request: Request) -> InProcessJobRunner:
    return cast(InProcessJobRunner, request.app.state.job_runner)


AnalysisServiceDependency = Annotated[SourceAnalysisService, Depends(get_analysis_service)]
AIServiceDependency = Annotated[AIService, Depends(get_ai_service)]
RequirementServiceDependency = Annotated[RequirementService, Depends(get_requirement_service)]
JobRunnerDependency = Annotated[InProcessJobRunner, Depends(get_job_runner)]


def get_jira_service(request: Request) -> JiraSyncService:
    return cast(JiraSyncService, request.app.state.jira_service)


JiraServiceDependency = Annotated[JiraSyncService, Depends(get_jira_service)]


def get_comparison_service(request: Request) -> ComparisonService:
    return cast(ComparisonService, request.app.state.comparison_service)


ComparisonServiceDependency = Annotated[ComparisonService, Depends(get_comparison_service)]


def get_test_case_service(request: Request) -> TestCaseService:
    return cast(TestCaseService, request.app.state.test_case_service)


TestCaseServiceDependency = Annotated[TestCaseService, Depends(get_test_case_service)]


def get_traceability_service(request: Request) -> TraceabilityService:
    return cast(TraceabilityService, request.app.state.traceability_service)


TraceabilityServiceDependency = Annotated[TraceabilityService, Depends(get_traceability_service)]


def get_coverage_service(request: Request) -> CoverageService:
    return cast(CoverageService, request.app.state.coverage_service)


CoverageServiceDependency = Annotated[CoverageService, Depends(get_coverage_service)]


def get_export_service(request: Request) -> ExportService:
    return cast(ExportService, request.app.state.export_service)


ExportServiceDependency = Annotated[ExportService, Depends(get_export_service)]


def get_gap_service(request: Request) -> GapSuggestionService:
    return cast(GapSuggestionService, request.app.state.gap_service)


GapServiceDependency = Annotated[GapSuggestionService, Depends(get_gap_service)]


def get_training_service(request: Request) -> TrainingDataService:
    return cast(TrainingDataService, request.app.state.training_service)


TrainingServiceDependency = Annotated[TrainingDataService, Depends(get_training_service)]

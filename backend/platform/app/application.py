import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import router
from app.core.config import Settings
from app.core.error_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, RequestSafetyMiddleware
from app.core.security import AuthenticationProvider, resolve_authentication_provider
from app.db.session import Database
from app.integrations.jira.client import JiraClient
from app.integrations.jira.mock_client import MockJiraClient
from app.integrations.llm.base import LLMProvider
from app.integrations.llm.embeddings import InternalEmbeddingProvider, MockEmbeddingProvider
from app.integrations.llm.internal_openai import InternalOpenAICompatibleProvider
from app.integrations.llm.mock_provider import MockLLMProvider
from app.schemas.common import ErrorResponse
from app.services.ai_service import AIService
from app.services.comparison_service import ComparisonService
from app.services.coverage_service import CoverageService
from app.services.export_service import ExportService
from app.services.gap_service import GapSuggestionService
from app.services.ingestion_service import IngestionService
from app.services.jira_service import JiraSyncService
from app.services.repository_source_service import RepositorySourceService
from app.services.source_analysis_service import SourceAnalysisService
from app.services.test_case_service import TestCaseService
from app.services.traceability_service import TraceabilityService
from app.services.training_service import TrainingDataService
from app.services.upload_storage import UploadStorage
from app.services.workflow_service import WorkflowExecutor
from app.workers.in_process import InProcessJobRunner

logger = logging.getLogger("tip.lifecycle")


def create_app(
    settings: Settings | None = None,
    *,
    authentication_provider: AuthenticationProvider | None = None,
    configure_app_logging: bool = True,
    repository_http_client: httpx.AsyncClient | None = None,
    llm_provider: LLMProvider | None = None,
) -> FastAPI:
    configuration = settings if settings is not None else Settings()
    provider = resolve_authentication_provider(configuration, authentication_provider)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        if configure_app_logging:
            configure_logging(configuration.log_level)
        database = Database(configuration)
        application.state.database = database
        storage = UploadStorage(configuration.storage_path)
        outbound = (
            repository_http_client
            if repository_http_client is not None
            else httpx.AsyncClient(
                timeout=configuration.repository_timeout_seconds,
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
                follow_redirects=False,
                trust_env=False,
            )
        )
        repository_service = RepositorySourceService(configuration, outbound)
        model_provider = llm_provider or (
            MockLLMProvider()
            if configuration.llm_provider == "mock"
            else InternalOpenAICompatibleProvider(configuration, outbound)
        )
        analysis_service = SourceAnalysisService(configuration, database)
        ai_service = AIService(configuration, database, model_provider)
        embeddings = (
            InternalEmbeddingProvider(
                configuration,
                InternalOpenAICompatibleProvider(
                    configuration.model_copy(
                        update={
                            "llm_model": configuration.embedding_model,
                            "llm_structured_output_enabled": True,
                        }
                    ),
                    outbound,
                ),
            )
            if configuration.embeddings_enabled
            else MockEmbeddingProvider()
        )
        comparison_service = ComparisonService(configuration, database, embeddings)
        test_case_service = TestCaseService(configuration, database)
        traceability_service = TraceabilityService(configuration, database, embeddings)
        coverage_service = CoverageService(database)
        export_service = ExportService(configuration, database)
        gap_service = GapSuggestionService(configuration, database, model_provider)
        training_service = TrainingDataService(configuration, database)
        jira_service = JiraSyncService(
            configuration,
            database,
            JiraClient(configuration, outbound) if configuration.jira_enabled else MockJiraClient(),
        )
        runner = InProcessJobRunner(
            configuration,
            database,
            IngestionService(configuration, database, storage, repository_service),
            storage,
            handlers={
                "ANALYZE_SOURCE": WorkflowExecutor(database, analysis_service.execute),
                "GENERATE_REQUIREMENTS": WorkflowExecutor(database, ai_service.execute),
                "SYNC_JIRA": WorkflowExecutor(database, jira_service.execute),
                "COMPARE_REQUIREMENTS": WorkflowExecutor(database, comparison_service.execute),
                "IMPORT_TEST_CASES": WorkflowExecutor(database, test_case_service.execute_import),
                "SUGGEST_TRACEABILITY": WorkflowExecutor(database, traceability_service.execute),
                "CALCULATE_COVERAGE": WorkflowExecutor(database, coverage_service.execute),
                "GENERATE_EXPORT": WorkflowExecutor(database, export_service.execute),
                "SUGGEST_COVERAGE_GAPS": WorkflowExecutor(database, gap_service.execute),
                "EXPORT_TRAINING_DATASET": WorkflowExecutor(
                    database, training_service.execute_export
                ),
            },
        )
        application.state.upload_storage = storage
        application.state.job_runner = runner
        application.state.repository_service = repository_service
        application.state.analysis_service = analysis_service
        application.state.ai_service = ai_service
        application.state.jira_service = jira_service
        application.state.comparison_service = comparison_service
        application.state.embeddings = embeddings
        application.state.test_case_service = test_case_service
        application.state.traceability_service = traceability_service
        application.state.coverage_service = coverage_service
        application.state.export_service = export_service
        application.state.gap_service = gap_service
        application.state.training_service = training_service
        logger.info("application_started", extra={"event": "application_started"})
        try:
            yield
        finally:
            await runner.close()
            if repository_http_client is None:
                await outbound.aclose()
            await database.dispose()
            logger.info("application_stopped", extra={"event": "application_stopped"})

    application = FastAPI(
        title=configuration.app_name,
        version=__version__,
        description=(
            "TIP: secure source analysis, evidence-linked requirements and review, read-only Jira, "
            "comparison, test cases, reviewed traceability, coverage, exports, gap suggestions, "
            "and curated training-data export. Optional integrations use explicit mocks or "
            "disabled adapters by default. AI suggestions are not approved facts or coverage."
        ),
        debug=False,
        lifespan=lifespan,
        docs_url="/docs" if configuration.docs_enabled else None,
        redoc_url="/redoc" if configuration.docs_enabled else None,
        openapi_url="/openapi.json" if configuration.docs_enabled else None,
        responses={
            status: {"model": ErrorResponse}
            for status in (400, 401, 403, 404, 405, 409, 413, 422, 429, 500, 502, 503)
        },
    )
    application.state.settings = configuration
    application.state.authentication_provider = provider
    register_exception_handlers(application)
    application.include_router(router, prefix=configuration.api_v1_prefix)

    application.add_middleware(
        RequestSafetyMiddleware, max_request_bytes=configuration.max_upload_size_mb * 1024 * 1024
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=configuration.cors_allowed_origins,
        allow_credentials=configuration.cors_allow_credentials,
        allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Request-ID",
            "X-Correlation-ID",
            "If-Match",
            "Idempotency-Key",
        ],
        expose_headers=["X-Request-ID", "X-Correlation-ID"],
        max_age=600,
    )
    application.add_middleware(RequestContextMiddleware)
    return application

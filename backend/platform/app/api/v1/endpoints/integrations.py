from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import get_current_user, get_settings
from app.integrations.llm.base import ProviderHealth
from app.schemas.common import ListResponse, PaginationParameters, list_response

router = APIRouter(tags=["Integration Configuration"], dependencies=[Depends(get_current_user)])


@router.get("/integrations", response_model=ListResponse[ProviderHealth])
async def integration_status(
    request: Request, query: Annotated[PaginationParameters, Query()]
) -> ListResponse[ProviderHealth]:
    settings = get_settings(request)
    rows = [
        ProviderHealth(
            provider="llm",
            mode="mock" if settings.llm_provider == "mock" else "live",
            configured=settings.llm_provider == "mock"
            or bool(settings.llm_base_url and settings.llm_model),
            connected=False,
            message="Mock model API linked."
            if settings.llm_provider == "mock"
            else "Configured endpoint slot; use the model health check to verify connectivity.",
        ),
        ProviderHealth(
            provider="jira",
            mode="live" if settings.jira_enabled else "mock",
            configured=not settings.jira_enabled or bool(settings.jira_base_url),
            connected=False,
            message="Mock Jira API linked."
            if not settings.jira_enabled
            else "Live Jira selected; use test-connection to verify the service account.",
        ),
        ProviderHealth(
            provider="embeddings",
            mode="live" if settings.embeddings_enabled else "mock",
            configured=not settings.embeddings_enabled
            or bool(settings.llm_base_url and settings.embedding_model),
            connected=False,
            message="Mock embeddings linked."
            if not settings.embeddings_enabled
            else "Internal embedding endpoint selected; connectivity is not checked here.",
        ),
    ]
    for name, enabled, base in (
        ("github", settings.github_enabled, settings.github_base_url),
        ("gitlab", settings.gitlab_enabled, settings.gitlab_base_url),
    ):
        rows.append(
            ProviderHealth(
                provider=name,
                mode="live" if enabled else "disabled",
                configured=enabled and bool(base),
                connected=False,
                message="Repository API selected; validate an approved repository to check access."
                if enabled
                else "Repository API endpoint slot is disabled.",
            )
        )
    for name in ("qtest", "tosca"):
        rows.append(
            ProviderHealth(
                provider=name,
                mode="mock",
                configured=False,
                connected=False,
                message="Test API linked (mock); live integration awaits an approved API contract.",
            )
        )
    start = (query.page - 1) * query.page_size
    return list_response(request, rows[start : start + query.page_size], query, len(rows))

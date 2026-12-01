from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    JiraServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.integrations.llm.base import ProviderHealth
from app.schemas.common import (
    ListResponse,
    PaginationParameters,
    ResourceResponse,
    list_response,
    resource_response,
)
from app.schemas.jira import (
    JiraItemQuery,
    JiraItemRead,
    JiraProject,
    JiraProjectKey,
    JiraSearchRequest,
    JiraSyncRead,
    JiraType,
)
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Jira"], dependencies=[Depends(get_current_user)])
write_access = [Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))]


@router.post("/integrations/jira/test-connection", response_model=ResourceResponse[ProviderHealth])
async def test_connection(
    request: Request, service: JiraServiceDependency
) -> ResourceResponse[ProviderHealth]:
    return resource_response(request, await service.client.health())


@router.get("/integrations/jira/projects", response_model=ListResponse[JiraProject])
async def projects(
    request: Request,
    service: JiraServiceDependency,
    query: Annotated[PaginationParameters, Query()],
) -> ListResponse[JiraProject]:
    data, total = await service.client.projects(query.page, query.page_size)
    return list_response(request, data, query, total)


@router.get(
    "/integrations/jira/projects/{jira_project_key}/issue-types",
    response_model=ListResponse[JiraType],
)
async def issue_types(
    request: Request,
    jira_project_key: JiraProjectKey,
    service: JiraServiceDependency,
    query: Annotated[PaginationParameters, Query()],
) -> ListResponse[JiraType]:
    data = await service.client.issue_types(jira_project_key)
    start = (query.page - 1) * query.page_size
    return list_response(request, data[start : start + query.page_size], query, len(data))


@router.post(
    "/projects/{project_id}/jira/sync",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=write_access,
)
@router.post(
    "/projects/{project_id}/jira/search",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=write_access,
)
async def synchronize(
    request: Request,
    project_id: UUID,
    payload: JiraSearchRequest,
    service: JiraServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/jira/issues", response_model=ListResponse[JiraItemRead])
async def issues(
    request: Request,
    project_id: UUID,
    service: JiraServiceDependency,
    query: Annotated[JiraItemQuery, Query()],
) -> ListResponse[JiraItemRead]:
    data, total = await service.issues(project_id, query)
    return list_response(request, data, query, total)


@router.get(
    "/projects/{project_id}/jira/issues/{issue_key}", response_model=ResourceResponse[JiraItemRead]
)
async def issue(
    request: Request, project_id: UUID, issue_key: str, service: JiraServiceDependency
) -> ResourceResponse[JiraItemRead]:
    return resource_response(request, await service.issue(project_id, issue_key))


@router.get("/projects/{project_id}/jira/sync-runs", response_model=ListResponse[JiraSyncRead])
async def sync_runs(
    request: Request,
    project_id: UUID,
    service: JiraServiceDependency,
    query: Annotated[PaginationParameters, Query()],
) -> ListResponse[JiraSyncRead]:
    data, total = await service.runs(project_id, query.page, query.page_size)
    return list_response(request, data, query, total)

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    ComparisonServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.comparison import ComparisonRequest, MatchQuery, MatchRead, MatchReviewRequest
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Requirement Comparison"], dependencies=[Depends(get_current_user)])


@router.post(
    "/projects/{project_id}/requirements/compare",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def compare(
    request: Request,
    project_id: UUID,
    payload: ComparisonRequest,
    service: ComparisonServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/requirement-matches", response_model=ListResponse[MatchRead])
async def matches(
    request: Request,
    project_id: UUID,
    service: ComparisonServiceDependency,
    query: Annotated[MatchQuery, Query()],
) -> ListResponse[MatchRead]:
    data, total = await service.list_matches(project_id, query)
    return list_response(request, data, query, total)


@router.post(
    "/requirement-matches/{match_id}/review",
    response_model=ResourceResponse[MatchRead],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.TESTER))],
)
async def review(
    request: Request,
    match_id: UUID,
    payload: MatchReviewRequest,
    service: ComparisonServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[MatchRead]:
    return resource_response(request, await service.review(match_id, payload, context))

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    GapServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.assistance import GapQuery, GapRead, GapRequest, GapReviewRequest
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Coverage Gap Suggestions"], dependencies=[Depends(get_current_user)])


@router.post(
    "/projects/{project_id}/coverage/gap-suggestions/generate",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def generate(
    request: Request,
    project_id: UUID,
    payload: GapRequest,
    service: GapServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/coverage/gap-suggestions", response_model=ListResponse[GapRead])
async def suggestions(
    request: Request,
    project_id: UUID,
    service: GapServiceDependency,
    query: Annotated[GapQuery, Query()],
) -> ListResponse[GapRead]:
    data, total = await service.list_suggestions(project_id, query)
    return list_response(request, data, query, total)


@router.post(
    "/gap-suggestions/{suggestion_id}/review",
    response_model=ResourceResponse[GapRead],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.TESTER))],
)
async def review(
    request: Request,
    suggestion_id: UUID,
    payload: GapReviewRequest,
    service: GapServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[GapRead]:
    return resource_response(request, await service.review(suggestion_id, payload, context))

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    CoverageServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.coverage import CoverageFilters, CoverageRead, UncoveredQuery
from app.schemas.requirement import RequirementRead
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Coverage"], dependencies=[Depends(get_current_user)])


@router.post(
    "/projects/{project_id}/coverage/calculate",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def calculate(
    request: Request,
    project_id: UUID,
    payload: CoverageFilters,
    service: CoverageServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/coverage", response_model=ResourceResponse[CoverageRead])
async def current(
    request: Request,
    project_id: UUID,
    service: CoverageServiceDependency,
    filters: Annotated[CoverageFilters, Query()],
) -> ResourceResponse[CoverageRead]:
    return resource_response(request, await service.read_latest(project_id, filters))


@router.get(
    "/projects/{project_id}/coverage/uncovered-requirements",
    response_model=ListResponse[RequirementRead],
)
async def uncovered(
    request: Request,
    project_id: UUID,
    service: CoverageServiceDependency,
    query: Annotated[UncoveredQuery, Query()],
) -> ListResponse[RequirementRead]:
    data, total = await service.uncovered(project_id, query)
    return list_response(request, data, query, total)

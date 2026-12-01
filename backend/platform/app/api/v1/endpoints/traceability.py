from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    JobRunnerDependency,
    OperationContextDependency,
    TraceabilityServiceDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.traceability import (
    ManualMappingRequest,
    MappingQuery,
    MappingRead,
    MappingReviewRequest,
    TraceabilityRequest,
)
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Traceability"], dependencies=[Depends(get_current_user)])
review_access = [Depends(require_roles(Role.ADMIN, Role.TESTER))]


@router.post(
    "/projects/{project_id}/traceability/generate",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def generate(
    request: Request,
    project_id: UUID,
    payload: TraceabilityRequest,
    service: TraceabilityServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.post(
    "/projects/{project_id}/traceability/manual",
    status_code=201,
    response_model=ResourceResponse[MappingRead],
    dependencies=review_access,
)
async def manual(
    request: Request,
    project_id: UUID,
    payload: ManualMappingRequest,
    service: TraceabilityServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[MappingRead]:
    return resource_response(request, await service.manual(project_id, payload, context))


@router.get("/projects/{project_id}/traceability", response_model=ListResponse[MappingRead])
async def mappings(
    request: Request,
    project_id: UUID,
    service: TraceabilityServiceDependency,
    query: Annotated[MappingQuery, Query()],
) -> ListResponse[MappingRead]:
    data, total = await service.list_links(project_id, query)
    return list_response(request, data, query, total)


@router.post(
    "/traceability/{mapping_id}/review",
    response_model=ResourceResponse[MappingRead],
    dependencies=review_access,
)
async def review(
    request: Request,
    mapping_id: UUID,
    payload: MappingReviewRequest,
    service: TraceabilityServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[MappingRead]:
    return resource_response(request, await service.review(mapping_id, payload, context))

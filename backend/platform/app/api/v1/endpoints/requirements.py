from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    AIServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    RequirementServiceDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.integrations.llm.base import ProviderHealth
from app.schemas.analysis import EvidenceRead
from app.schemas.common import (
    ListResponse,
    PaginationParameters,
    ResourceResponse,
    list_response,
    resource_response,
)
from app.schemas.requirement import (
    GenerateRequirementsRequest,
    RegenerateRequirementRequest,
    RequirementCreate,
    RequirementHistoryQuery,
    RequirementQuery,
    RequirementRead,
    RequirementReviewRequest,
    RequirementUpdate,
)
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Requirements"], dependencies=[Depends(get_current_user)])
write_access = [Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))]
review_access = [Depends(require_roles(Role.ADMIN, Role.TESTER))]


@router.post(
    "/projects/{project_id}/requirements/generate",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=write_access,
)
async def generate(
    request: Request,
    project_id: UUID,
    payload: GenerateRequirementsRequest,
    service: AIServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.post(
    "/projects/{project_id}/requirements",
    status_code=201,
    response_model=ResourceResponse[RequirementRead],
    dependencies=write_access,
)
async def create_requirement(
    request: Request,
    project_id: UUID,
    payload: RequirementCreate,
    service: RequirementServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[RequirementRead]:
    return resource_response(request, await service.create(project_id, payload, context))


@router.get("/projects/{project_id}/requirements", response_model=ListResponse[RequirementRead])
async def list_requirements(
    request: Request,
    project_id: UUID,
    service: RequirementServiceDependency,
    query: Annotated[RequirementQuery, Query()],
) -> ListResponse[RequirementRead]:
    data, total = await service.list_requirements(project_id, query)
    return list_response(request, data, query, total)


@router.get("/requirements/{requirement_id}", response_model=ResourceResponse[RequirementRead])
async def get_requirement(
    request: Request, requirement_id: UUID, service: RequirementServiceDependency
) -> ResourceResponse[RequirementRead]:
    return resource_response(request, await service.read(requirement_id))


@router.patch(
    "/requirements/{requirement_id}",
    response_model=ResourceResponse[RequirementRead],
    dependencies=write_access,
)
async def edit_requirement(
    request: Request,
    requirement_id: UUID,
    payload: RequirementUpdate,
    service: RequirementServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[RequirementRead]:
    return resource_response(request, await service.edit(requirement_id, payload, context))


@router.post(
    "/requirements/{requirement_id}/review",
    response_model=ResourceResponse[RequirementRead],
    dependencies=review_access,
)
async def review_requirement(
    request: Request,
    requirement_id: UUID,
    payload: RequirementReviewRequest,
    service: RequirementServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[RequirementRead]:
    return resource_response(request, await service.review(requirement_id, payload, context))


@router.post(
    "/requirements/{requirement_id}/regenerate",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=write_access,
)
async def regenerate(
    request: Request,
    requirement_id: UUID,
    payload: RegenerateRequirementRequest,
    service: AIServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.regenerate(requirement_id, payload, context, idempotency_key, runner)
    )


@router.get("/requirements/{requirement_id}/evidence", response_model=ListResponse[EvidenceRead])
async def evidence(
    request: Request,
    requirement_id: UUID,
    service: RequirementServiceDependency,
    query: Annotated[PaginationParameters, Query()],
) -> ListResponse[EvidenceRead]:
    data, total = await service.evidence(requirement_id, query.page, query.page_size)
    return list_response(request, data, query, total)


@router.get("/requirements/{requirement_id}/history", response_model=ListResponse[dict[str, Any]])
async def history(
    request: Request,
    requirement_id: UUID,
    service: RequirementServiceDependency,
    query: Annotated[RequirementHistoryQuery, Query()],
) -> ListResponse[dict[str, Any]]:
    data, total = await service.history(
        requirement_id, query.page, query.page_size, query.sort_order == "desc"
    )
    return list_response(request, data, query, total)


@router.get("/integrations/llm/health", response_model=ResourceResponse[ProviderHealth])
async def model_health(
    request: Request, service: AIServiceDependency
) -> ResourceResponse[ProviderHealth]:
    return resource_response(request, await service.provider.health())

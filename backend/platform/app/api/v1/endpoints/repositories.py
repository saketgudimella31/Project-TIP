from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.api.dependencies import (
    OperationContextDependency,
    RepositoryServiceDependency,
    SourceServiceDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.repository import (
    RepositoryEntry,
    RepositoryMetadata,
    RepositoryRequest,
    RepositorySelection,
    RepositoryTreeRequest,
)
from app.schemas.source import UploadReceipt

router = APIRouter(tags=["Repositories"], dependencies=[Depends(get_current_user)])


@router.post("/repositories/validate", response_model=ResourceResponse[RepositoryMetadata])
async def validate_repository(
    request: Request, payload: RepositoryRequest, service: RepositoryServiceDependency
) -> ResourceResponse[RepositoryMetadata]:
    return resource_response(request, await service.validate(payload))


@router.post("/repositories/tree", response_model=ListResponse[RepositoryEntry])
async def browse_repository(
    request: Request, payload: RepositoryTreeRequest, service: RepositoryServiceDependency
) -> ListResponse[RepositoryEntry]:
    data, total = await service.tree(payload)
    return list_response(request, data, payload, total)


@router.post(
    "/projects/{project_id}/sources/repository",
    status_code=202,
    response_model=ResourceResponse[UploadReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def ingest_repository(
    request: Request,
    project_id: UUID,
    payload: RepositorySelection,
    service: SourceServiceDependency,
    context: OperationContextDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[UploadReceipt]:
    return resource_response(
        request, await service.repository(project_id, payload, context, idempotency_key)
    )

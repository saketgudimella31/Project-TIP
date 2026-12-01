from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from app.api.dependencies import (
    CurrentUser,
    ExportServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.export import ExportQuery, ExportRead, ExportRequest
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Exports"], dependencies=[Depends(get_current_user)])


@router.post(
    "/projects/{project_id}/exports",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def generate(
    request: Request,
    project_id: UUID,
    payload: ExportRequest,
    service: ExportServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/exports", response_model=ListResponse[ExportRead])
async def list_exports(
    request: Request,
    project_id: UUID,
    service: ExportServiceDependency,
    query: Annotated[ExportQuery, Query()],
) -> ListResponse[ExportRead]:
    data, total = await service.list_exports(project_id, query)
    return list_response(request, data, query, total)


@router.get("/exports/{export_id}", response_model=ResourceResponse[ExportRead])
async def get_export(
    request: Request, export_id: UUID, service: ExportServiceDependency
) -> ResourceResponse[ExportRead]:
    return resource_response(request, await service.read(export_id))


@router.get("/exports/{export_id}/download")
async def download(
    export_id: UUID, service: ExportServiceDependency, identity: CurrentUser
) -> Response:
    content, media_type, filename = await service.download(export_id, identity)
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

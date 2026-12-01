from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, Query, Request, UploadFile

from app.api.dependencies import (
    OperationContextDependency,
    SourceServiceDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.source import (
    ChunkUploadRequest,
    CompleteUploadRequest,
    FileIssue,
    FileQuery,
    InventoryQuery,
    InventoryRead,
    PartQuery,
    ReportQuery,
    SourceFileRead,
    SourceQuery,
    SourceRead,
    UploadPartRead,
    UploadReceipt,
)

router = APIRouter(
    prefix="/projects/{project_id}", tags=["Sources"], dependencies=[Depends(get_current_user)]
)
write_access = [Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))]
IdempotencyKey = Annotated[UUID | None, Header(alias="Idempotency-Key")]


@router.post(
    "/sources/files",
    status_code=202,
    response_model=ResourceResponse[UploadReceipt],
    dependencies=write_access,
)
async def upload_files(
    request: Request,
    project_id: UUID,
    service: SourceServiceDependency,
    context: OperationContextDependency,
    files: Annotated[list[UploadFile], File()],
    paths: Annotated[list[str] | None, Form()] = None,
    idempotency_key: IdempotencyKey = None,
) -> ResourceResponse[UploadReceipt]:
    return resource_response(
        request, await service.upload_files(project_id, files, paths, context, idempotency_key)
    )


@router.post(
    "/sources/zip",
    status_code=202,
    response_model=ResourceResponse[UploadReceipt],
    dependencies=write_access,
)
async def upload_zip(
    request: Request,
    project_id: UUID,
    service: SourceServiceDependency,
    context: OperationContextDependency,
    file: Annotated[UploadFile, File()],
    idempotency_key: IdempotencyKey = None,
) -> ResourceResponse[UploadReceipt]:
    return resource_response(
        request,
        await service.upload_files(
            project_id, [file], None, context, idempotency_key, archive=True
        ),
    )


@router.post(
    "/sources/chunks", response_model=ResourceResponse[UploadReceipt], dependencies=write_access
)
async def upload_chunk(
    request: Request,
    project_id: UUID,
    payload: ChunkUploadRequest,
    service: SourceServiceDependency,
    context: OperationContextDependency,
    idempotency_key: IdempotencyKey = None,
) -> ResourceResponse[UploadReceipt]:
    return resource_response(
        request, await service.upload_chunk(project_id, payload, context, idempotency_key)
    )


@router.post(
    "/sources/{source_id}/complete",
    status_code=202,
    response_model=ResourceResponse[UploadReceipt],
    dependencies=write_access,
)
async def complete_upload(
    request: Request,
    project_id: UUID,
    source_id: UUID,
    payload: CompleteUploadRequest,
    service: SourceServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[UploadReceipt]:
    return resource_response(
        request, await service.complete(project_id, source_id, payload, context)
    )


@router.get("/sources", response_model=ListResponse[SourceRead])
async def list_sources(
    request: Request,
    project_id: UUID,
    service: SourceServiceDependency,
    query: Annotated[SourceQuery, Query()],
) -> ListResponse[SourceRead]:
    data, total = await service.list_sources(project_id, query)
    return list_response(request, data, query, total)


@router.get("/sources/{source_id}", response_model=ResourceResponse[SourceRead])
async def get_source(
    request: Request, project_id: UUID, source_id: UUID, service: SourceServiceDependency
) -> ResourceResponse[SourceRead]:
    return resource_response(request, await service.get_source(project_id, source_id))


@router.get("/sources/{source_id}/files", response_model=ListResponse[SourceFileRead])
async def source_files(
    request: Request,
    project_id: UUID,
    source_id: UUID,
    service: SourceServiceDependency,
    query: Annotated[FileQuery, Query()],
) -> ListResponse[SourceFileRead]:
    data, total = await service.list_files(project_id, source_id, query)
    return list_response(request, data, query, total)


@router.get("/sources/{source_id}/report", response_model=ListResponse[FileIssue])
async def ingestion_report(
    request: Request,
    project_id: UUID,
    source_id: UUID,
    service: SourceServiceDependency,
    query: Annotated[ReportQuery, Query()],
) -> ListResponse[FileIssue]:
    data, total = await service.report(project_id, source_id, query)
    return list_response(request, data, query, total)


@router.get("/sources/{source_id}/chunks", response_model=ListResponse[UploadPartRead])
async def uploaded_chunks(
    request: Request,
    project_id: UUID,
    source_id: UUID,
    service: SourceServiceDependency,
    query: Annotated[PartQuery, Query()],
) -> ListResponse[UploadPartRead]:
    data, total = await service.parts(project_id, source_id, query)
    return list_response(request, data, query, total)


@router.get("/inventory", response_model=ListResponse[InventoryRead])
async def inventory(
    request: Request,
    project_id: UUID,
    service: SourceServiceDependency,
    query: Annotated[InventoryQuery, Query()],
) -> ListResponse[InventoryRead]:
    data, total = await service.inventory(project_id, query)
    return list_response(request, data, query, total)

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    JobRunnerDependency,
    OperationContextDependency,
    TrainingServiceDependency,
    require_roles,
)
from app.core.constants import Role
from app.schemas.assistance import (
    DatasetExportRequest,
    TrainingQuery,
    TrainingRecordCreate,
    TrainingRecordRead,
    TrainingReviewRequest,
)
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(
    tags=["Training Data Curation"], dependencies=[Depends(require_roles(Role.ADMIN, Role.TESTER))]
)


@router.post(
    "/projects/{project_id}/training-records",
    status_code=201,
    response_model=ResourceResponse[TrainingRecordRead],
)
async def curate(
    request: Request,
    project_id: UUID,
    payload: TrainingRecordCreate,
    service: TrainingServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[TrainingRecordRead]:
    return resource_response(request, await service.create(project_id, payload, context))


@router.get(
    "/projects/{project_id}/training-records", response_model=ListResponse[TrainingRecordRead]
)
async def records(
    request: Request,
    project_id: UUID,
    service: TrainingServiceDependency,
    query: Annotated[TrainingQuery, Query()],
) -> ListResponse[TrainingRecordRead]:
    data, total = await service.list_records(project_id, query)
    return list_response(request, data, query, total)


@router.post(
    "/training-records/{record_id}/review", response_model=ResourceResponse[TrainingRecordRead]
)
async def review(
    request: Request,
    record_id: UUID,
    payload: TrainingReviewRequest,
    service: TrainingServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[TrainingRecordRead]:
    return resource_response(request, await service.review(record_id, payload, context))


@router.post(
    "/projects/{project_id}/training-datasets/export",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
)
async def export(
    request: Request,
    project_id: UUID,
    payload: DatasetExportRequest,
    service: TrainingServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start_export(project_id, payload, context, idempotency_key, runner)
    )

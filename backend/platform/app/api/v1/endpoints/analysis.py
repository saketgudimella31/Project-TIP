from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request

from app.api.dependencies import (
    AnalysisServiceDependency,
    JobRunnerDependency,
    OperationContextDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.analysis import (
    AnalysisQuery,
    AnalysisRead,
    AnalysisRequest,
    ChunkQuery,
    EvidenceRead,
    FileAnalysisRead,
)
from app.schemas.common import (
    ListResponse,
    PaginationParameters,
    ResourceResponse,
    list_response,
    resource_response,
)
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Analysis"], dependencies=[Depends(get_current_user)])


@router.post(
    "/projects/{project_id}/analysis",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def start_analysis(
    request: Request,
    project_id: UUID,
    payload: AnalysisRequest,
    service: AnalysisServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.start(project_id, payload, context, idempotency_key, runner)
    )


@router.get("/projects/{project_id}/analysis-runs", response_model=ListResponse[AnalysisRead])
async def list_analysis(
    request: Request,
    project_id: UUID,
    service: AnalysisServiceDependency,
    query: Annotated[AnalysisQuery, Query()],
) -> ListResponse[AnalysisRead]:
    data, total = await service.list_runs(project_id, query)
    return list_response(request, data, query, total)


@router.get("/analysis-runs/{analysis_run_id}", response_model=ResourceResponse[AnalysisRead])
async def get_analysis(
    request: Request, analysis_run_id: UUID, service: AnalysisServiceDependency
) -> ResourceResponse[AnalysisRead]:
    return resource_response(request, await service.read(analysis_run_id))


@router.get(
    "/analysis-runs/{analysis_run_id}/components", response_model=ListResponse[FileAnalysisRead]
)
async def get_components(
    request: Request,
    analysis_run_id: UUID,
    service: AnalysisServiceDependency,
    query: Annotated[PaginationParameters, Query()],
) -> ListResponse[FileAnalysisRead]:
    data, total = await service.components(analysis_run_id, query.page, query.page_size)
    return list_response(
        request, [FileAnalysisRead.model_validate(item) for item in data], query, total
    )


@router.get("/projects/{project_id}/source-chunks", response_model=ListResponse[EvidenceRead])
async def list_chunks(
    request: Request,
    project_id: UUID,
    service: AnalysisServiceDependency,
    query: Annotated[ChunkQuery, Query()],
) -> ListResponse[EvidenceRead]:
    data, total = await service.list_chunks(project_id, query)
    return list_response(request, data, query, total)

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, Query, Request, UploadFile

from app.api.dependencies import (
    JobRunnerDependency,
    OperationContextDependency,
    TestCaseServiceDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.integrations.llm.base import ProviderHealth
from app.integrations.test_management.qtest import QTestProvider
from app.integrations.test_management.tosca import ToscaProvider
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.test_case import (
    ImportReport,
    TestCaseContent,
    TestCaseQuery,
    TestCaseRead,
    TestCaseUpdate,
)
from app.schemas.workflow import WorkflowReceipt

router = APIRouter(tags=["Test Cases"], dependencies=[Depends(get_current_user)])
write_access = [Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))]


@router.post(
    "/projects/{project_id}/test-cases",
    status_code=201,
    response_model=ResourceResponse[TestCaseRead],
    dependencies=write_access,
)
async def create(
    request: Request,
    project_id: UUID,
    payload: TestCaseContent,
    service: TestCaseServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[TestCaseRead]:
    return resource_response(request, await service.create(project_id, payload, context))


@router.get("/projects/{project_id}/test-cases", response_model=ListResponse[TestCaseRead])
async def list_cases(
    request: Request,
    project_id: UUID,
    service: TestCaseServiceDependency,
    query: Annotated[TestCaseQuery, Query()],
) -> ListResponse[TestCaseRead]:
    data, total = await service.list_cases(project_id, query)
    return list_response(request, data, query, total)


@router.get("/test-cases/{test_case_id}", response_model=ResourceResponse[TestCaseRead])
async def get_case(
    request: Request, test_case_id: UUID, service: TestCaseServiceDependency
) -> ResourceResponse[TestCaseRead]:
    return resource_response(request, await service.read(test_case_id))


@router.patch(
    "/test-cases/{test_case_id}",
    response_model=ResourceResponse[TestCaseRead],
    dependencies=write_access,
)
async def update(
    request: Request,
    test_case_id: UUID,
    payload: TestCaseUpdate,
    service: TestCaseServiceDependency,
    context: OperationContextDependency,
) -> ResourceResponse[TestCaseRead]:
    return resource_response(request, await service.update(test_case_id, payload, context))


@router.post(
    "/projects/{project_id}/test-cases/import",
    status_code=202,
    response_model=ResourceResponse[WorkflowReceipt],
    dependencies=write_access,
)
async def import_cases(
    request: Request,
    project_id: UUID,
    file: Annotated[UploadFile, File()],
    service: TestCaseServiceDependency,
    context: OperationContextDependency,
    runner: JobRunnerDependency,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> ResourceResponse[WorkflowReceipt]:
    return resource_response(
        request, await service.import_file(project_id, file, context, idempotency_key, runner)
    )


@router.get("/test-case-imports/{import_id}", response_model=ResourceResponse[ImportReport])
async def import_report(
    request: Request, import_id: UUID, service: TestCaseServiceDependency
) -> ResourceResponse[ImportReport]:
    return resource_response(request, await service.import_report(import_id))


@router.post(
    "/integrations/test-management/{provider}/test-connection",
    response_model=ResourceResponse[ProviderHealth],
)
async def test_management(
    request: Request, provider: Literal["qtest", "tosca"]
) -> ResourceResponse[ProviderHealth]:
    adapter = QTestProvider() if provider == "qtest" else ToscaProvider()
    return resource_response(request, await adapter.health())

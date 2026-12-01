from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import (
    OperationContextDependency,
    SessionDependency,
    get_current_user,
    require_roles,
)
from app.core.constants import Role
from app.schemas.common import ListResponse, ResourceResponse, list_response, resource_response
from app.schemas.project import ProjectCreate, ProjectQuery, ProjectRead, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter(prefix="/projects", tags=["Projects"], dependencies=[Depends(get_current_user)])
write_access = [Depends(require_roles(Role.ADMIN, Role.ANALYST))]


@router.post(
    "", status_code=201, response_model=ResourceResponse[ProjectRead], dependencies=write_access
)
async def create_project(
    request: Request,
    payload: ProjectCreate,
    session: SessionDependency,
    context: OperationContextDependency,
) -> ResourceResponse[ProjectRead]:
    return resource_response(request, await ProjectService(session).create(payload, context))


@router.get("", response_model=ListResponse[ProjectRead])
async def list_projects(
    request: Request,
    session: SessionDependency,
    query: Annotated[ProjectQuery, Query()],
) -> ListResponse[ProjectRead]:
    data, total = await ProjectService(session).list(query)
    return list_response(request, data, query, total)


@router.get("/{project_id}", response_model=ResourceResponse[ProjectRead])
async def get_project(
    request: Request, project_id: UUID, session: SessionDependency
) -> ResourceResponse[ProjectRead]:
    return resource_response(request, await ProjectService(session).get(project_id))


@router.patch(
    "/{project_id}", response_model=ResourceResponse[ProjectRead], dependencies=write_access
)
async def update_project(
    request: Request,
    project_id: UUID,
    payload: ProjectUpdate,
    session: SessionDependency,
    context: OperationContextDependency,
) -> ResourceResponse[ProjectRead]:
    return resource_response(
        request, await ProjectService(session).update(project_id, payload, context)
    )


@router.delete(
    "/{project_id}", response_model=ResourceResponse[ProjectRead], dependencies=write_access
)
async def archive_project(
    request: Request,
    project_id: UUID,
    session: SessionDependency,
    context: OperationContextDependency,
    expected_version: Annotated[int, Query(ge=1)],
) -> ResourceResponse[ProjectRead]:
    return resource_response(
        request, await ProjectService(session).archive(project_id, expected_version, context)
    )

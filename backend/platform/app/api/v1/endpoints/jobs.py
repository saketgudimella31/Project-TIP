from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import JobServiceDependency, get_current_user, require_roles
from app.core.constants import Role
from app.schemas.common import ResourceResponse, resource_response
from app.schemas.source import JobRead

router = APIRouter(prefix="/jobs", tags=["Jobs"], dependencies=[Depends(get_current_user)])


@router.get("/{job_id}", response_model=ResourceResponse[JobRead])
async def get_job(
    request: Request, job_id: UUID, service: JobServiceDependency
) -> ResourceResponse[JobRead]:
    return resource_response(request, await service.get(job_id))


@router.post(
    "/{job_id}/cancel",
    response_model=ResourceResponse[JobRead],
    dependencies=[Depends(require_roles(Role.ADMIN, Role.ANALYST, Role.TESTER))],
)
async def cancel_job(
    request: Request, job_id: UUID, service: JobServiceDependency
) -> ResourceResponse[JobRead]:
    return resource_response(request, await service.cancel(job_id))

from fastapi import APIRouter, Request

from app.api.dependencies import HealthServiceDependency
from app.schemas.common import ErrorResponse, ResourceResponse, resource_response
from app.schemas.health import HealthStatus

router = APIRouter(prefix="/health", tags=["Health"])


@router.get(
    "", response_model=ResourceResponse[HealthStatus], summary="Application liveness summary"
)
async def health(
    request: Request, service: HealthServiceDependency
) -> ResourceResponse[HealthStatus]:
    return resource_response(request, service.liveness())


@router.get("/live", response_model=ResourceResponse[HealthStatus], summary="Process liveness")
async def live(
    request: Request, service: HealthServiceDependency
) -> ResourceResponse[HealthStatus]:
    return resource_response(request, service.liveness())


@router.get(
    "/ready",
    response_model=ResourceResponse[HealthStatus],
    responses={503: {"model": ErrorResponse, "description": "Database or schema not ready"}},
    summary="Database and schema readiness",
)
async def ready(
    request: Request, service: HealthServiceDependency
) -> ResourceResponse[HealthStatus]:
    return resource_response(request, await service.readiness())

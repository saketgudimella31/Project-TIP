from fastapi import APIRouter, Request

from app.api.dependencies import CurrentUser
from app.schemas.common import ResourceResponse, resource_response
from app.schemas.identity import Identity

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get(
    "/me", response_model=ResourceResponse[Identity], summary="Current authenticated identity"
)
async def current_identity(request: Request, identity: CurrentUser) -> ResourceResponse[Identity]:
    return resource_response(request, identity)

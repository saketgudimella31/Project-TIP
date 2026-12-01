from uuid import UUID

from fastapi import Request
from pydantic import AwareDatetime, BaseModel, Field, JsonValue

from app.core.time import utc_now


class ResponseMeta(BaseModel):
    request_id: UUID
    timestamp: AwareDatetime = Field(default_factory=utc_now)


class ResourceResponse[ResourceT](BaseModel):
    data: ResourceT
    meta: ResponseMeta


class PaginationParameters(BaseModel):
    page: int = Field(default=1, ge=1, le=1000000)
    page_size: int = Field(default=20, ge=1, le=100)


class Pagination(BaseModel):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)


class ListResponse[ResourceT](BaseModel):
    data: list[ResourceT]
    pagination: Pagination
    meta: ResponseMeta


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, JsonValue] = Field(default_factory=dict)
    request_id: UUID


class ErrorResponse(BaseModel):
    error: ErrorDetail


def resource_response[ResourceT](request: Request, data: ResourceT) -> ResourceResponse[ResourceT]:
    return ResourceResponse(data=data, meta=ResponseMeta(request_id=request.state.request_id))


def list_response[ResourceT](
    request: Request, data: list[ResourceT], parameters: PaginationParameters, total_items: int
) -> ListResponse[ResourceT]:
    return ListResponse(
        data=data,
        pagination=Pagination(
            page=parameters.page,
            page_size=parameters.page_size,
            total_items=total_items,
            total_pages=(total_items + parameters.page_size - 1) // parameters.page_size,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )

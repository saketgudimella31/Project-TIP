import logging
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import JsonValue
from starlette.exceptions import HTTPException

from app.core.constants import ErrorCategory
from app.core.exceptions import DomainError
from app.schemas.common import ErrorDetail, ErrorResponse

logger = logging.getLogger("tip.errors")


def error_response(
    request: Request,
    code: str,
    message: str,
    status_code: int,
    category: ErrorCategory,
    details: dict[str, JsonValue] | None = None,
) -> JSONResponse:
    request_id = UUID(getattr(request.state, "request_id", str(uuid4())))
    request.state.error_code = code
    body = ErrorResponse(
        error=ErrorDetail(
            code=code,
            message=message,
            details={"category": category.value, **(details or {})},
            request_id=request_id,
        )
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


async def domain_exception_handler(request: Request, exception: Exception) -> JSONResponse:
    assert isinstance(exception, DomainError)
    response = error_response(
        request, exception.code, exception.message, exception.status_code, exception.category
    )
    if exception.status_code == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def validation_exception_handler(request: Request, exception: Exception) -> JSONResponse:
    assert isinstance(exception, RequestValidationError)
    # Pydantic input/context/message fields can contain passwords or entire request bodies.
    errors: list[JsonValue] = [
        {"location": list(error["loc"]), "type": error["type"]} for error in exception.errors()
    ]
    return error_response(
        request,
        "VALIDATION_ERROR",
        "One or more request fields are invalid.",
        422,
        ErrorCategory.USER_CORRECTABLE,
        {"errors": errors},
    )


async def http_exception_handler(request: Request, exception: Exception) -> JSONResponse:
    assert isinstance(exception, HTTPException)
    messages = {
        400: ("INVALID_REQUEST", "The request could not be processed."),
        401: ("AUTHENTICATION_REQUIRED", "Authentication is required."),
        403: ("PERMISSION_DENIED", "You do not have permission to perform this operation."),
        404: ("RESOURCE_NOT_FOUND", "The requested resource was not found."),
        405: ("METHOD_NOT_ALLOWED", "This HTTP method is not supported for this resource."),
        413: ("UPLOAD_TOO_LARGE", "The request exceeds the configured size limit."),
    }
    code, message = messages.get(
        exception.status_code, ("HTTP_ERROR", "The request could not be completed.")
    )
    category = (
        ErrorCategory.AUTHORIZATION
        if exception.status_code in {401, 403}
        else ErrorCategory.USER_CORRECTABLE
    )
    response = error_response(request, code, message, exception.status_code, category)
    if exception.status_code == 401:
        response.headers["WWW-Authenticate"] = "Bearer"
    if exception.status_code == 405 and exception.headers and "Allow" in exception.headers:
        response.headers["Allow"] = exception.headers["Allow"]
    return response


async def unexpected_exception_handler(request: Request, exception: Exception) -> JSONResponse:
    logger.error(
        "request_failed", extra={"event": "request_failed", "error_code": "INTERNAL_ERROR"}
    )
    return error_response(
        request, DomainError.code, DomainError.message, 500, ErrorCategory.INTERNAL
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, domain_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)

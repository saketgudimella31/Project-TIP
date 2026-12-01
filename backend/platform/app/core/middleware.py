import logging
import re
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import Request
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.error_handlers import (
    domain_exception_handler,
    http_exception_handler,
    unexpected_exception_handler,
)
from app.core.exceptions import DomainError, InvalidRequestError, UploadTooLargeError
from app.core.logging import correlation_id_context, request_id_context

logger = logging.getLogger("tip.requests")


def validated_identifier(value: str | None, fallback: str | None = None) -> str:
    if value and len(value) <= 36:
        try:
            return str(UUID(value))
        except ValueError:
            pass
    return fallback or str(uuid4())


def route_log_context(scope: Scope) -> dict[str, str]:
    context: dict[str, str] = {}
    parameters = scope.get("path_params", {})
    for field in ("project_id", "job_id"):
        value = parameters.get(field)
        if isinstance(value, UUID):
            context[field] = str(value)
        elif isinstance(value, str) and len(value) <= 36:
            try:
                context[field] = str(UUID(value))
            except ValueError:
                pass
    integrations = {"jira", "llm", "embeddings", "github", "gitlab", "qtest", "tosca"}
    endpoint = getattr(scope.get("route"), "path", "")
    # Use only the registered template and allowlisted values, never the raw URL.
    if isinstance(endpoint, str):
        for part in endpoint.split("/"):
            if part in integrations:
                context["integration"] = part
                break
        provider = parameters.get("provider")
        if "{provider}" in endpoint and isinstance(provider, str) and provider in integrations:
            context["integration"] = provider
    return context


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        request_id = validated_identifier(headers.get("x-request-id"))
        correlation_id = validated_identifier(headers.get("x-correlation-id"), request_id)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["correlation_id"] = correlation_id
        request_token = request_id_context.set(request_id)
        correlation_token = correlation_id_context.set(correlation_id)
        started_at = perf_counter()
        status_code = 500

        async def send_with_context(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                outgoing = MutableHeaders(scope=message)
                outgoing["X-Request-ID"] = request_id
                outgoing["X-Correlation-ID"] = correlation_id
                outgoing["X-Content-Type-Options"] = "nosniff"
                outgoing["Cache-Control"] = "no-store"
                outgoing["Referrer-Policy"] = "no-referrer"
            await send(message)

        try:
            await self.app(scope, receive, send_with_context)
        finally:
            route = scope.get("route")
            logger.info(
                "request_completed",
                extra={
                    "event": "request_completed",
                    "endpoint": getattr(route, "path", "unmatched"),
                    "http_status": status_code,
                    "duration_ms": round((perf_counter() - started_at) * 1000, 3),
                    "error_code": state.get("error_code"),
                    **route_log_context(scope),
                },
            )
            request_id_context.reset(request_token)
            correlation_id_context.reset(correlation_token)


class RequestSafetyMiddleware:
    def __init__(self, app: ASGIApp, max_request_bytes: int) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        response_started = False
        received_bytes = 0

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_request_bytes:
                    # HTTPException survives FastAPI's body-parser error translation.
                    raise HTTPException(status_code=413)
            return message

        try:
            lengths = request.headers.getlist("content-length")
            if lengths:
                if len(lengths) != 1 or re.fullmatch(r"[0-9]{1,20}", lengths[0]) is None:
                    raise InvalidRequestError()
                if int(lengths[0]) > self.max_request_bytes:
                    raise UploadTooLargeError()
            await self.app(scope, limited_receive, tracked_send)
        except Exception as exception:
            if response_started:
                raise
            if isinstance(exception, DomainError):
                response = await domain_exception_handler(request, exception)
            elif isinstance(exception, HTTPException):
                response = await http_exception_handler(request, exception)
            else:
                response = await unexpected_exception_handler(request, exception)
            await response(scope, receive, send)

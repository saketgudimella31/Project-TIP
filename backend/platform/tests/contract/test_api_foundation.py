from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, Request
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, Field

from app.api.dependencies import require_roles
from app.application import create_app
from app.core.config import Settings
from app.core.constants import Role
from app.core.exceptions import AuthenticationConfigurationError, DatabaseUnavailableError
from app.schemas.common import ListResponse, PaginationParameters, list_response
from app.schemas.identity import Identity

type ClientFactory = Callable[[FastAPI], AbstractAsyncContextManager[AsyncClient]]


@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/health/live"])
async def test_liveness_and_resource_contract(client: AsyncClient, path: str) -> None:
    response = await client.get(path)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"data", "meta"}
    assert body["data"]["status"] == "UP"
    assert UUID(body["meta"]["request_id"])
    assert body["meta"]["request_id"] == response.headers["X-Request-ID"]
    assert datetime.fromisoformat(body["meta"]["timestamp"]).utcoffset() == timedelta(0)
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


async def test_readiness_reports_missing_database_without_lying(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]


async def test_valid_trace_identifiers_are_preserved(client: AsyncClient) -> None:
    request_id, correlation_id = str(uuid4()), str(uuid4())
    response = await client.get(
        "/api/v1/health", headers={"X-Request-ID": request_id, "X-Correlation-ID": correlation_id}
    )
    assert response.headers["X-Request-ID"] == request_id
    assert response.headers["X-Correlation-ID"] == correlation_id
    assert response.json()["meta"]["request_id"] == request_id


async def test_invalid_trace_identifiers_are_replaced(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/health",
        headers={"X-Request-ID": "not-a-uuid", "X-Correlation-ID": "secret-canary"},
    )
    assert UUID(response.headers["X-Request-ID"])
    assert response.headers["X-Correlation-ID"] == response.headers["X-Request-ID"]
    assert "secret-canary" not in response.text


async def test_development_identity_ignores_spoofed_headers(client: AsyncClient) -> None:
    response = await client.get(
        "/api/v1/auth/me", headers={"X-User-ID": "spoofed", "X-Role": "VIEWER"}
    )
    assert response.status_code == 200
    identity = response.json()["data"]
    assert identity["subject"] == "local-developer"
    assert identity["roles"] == ["ADMIN"]
    assert identity["authentication_mode"] == "development"


def test_enabling_unimplemented_enterprise_auth_fails_closed() -> None:
    with pytest.raises(AuthenticationConfigurationError):
        create_app(Settings(_env_file=None, app_env="production", auth_enabled=True))


async def test_role_dependency_denies_a_viewer(client_factory: ClientFactory) -> None:
    application = create_app(
        Settings(_env_file=None, development_user_role="VIEWER"), configure_app_logging=False
    )

    @application.get("/test-admin")
    async def admin_only(
        identity: Annotated[Identity, Depends(require_roles(Role.ADMIN))],
    ) -> dict[str, str]:
        return {"subject": identity.subject}

    async with client_factory(application) as client:
        response = await client.get("/test-admin")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "PERMISSION_DENIED"


async def test_cors_allows_only_the_configured_frontend(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health", headers={"Origin": "http://localhost:5173"})
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert "X-Request-ID" in response.headers["Access-Control-Expose-Headers"]
    untrusted = await client.get(
        "/api/v1/health", headers={"Origin": "https://untrusted.example.test"}
    )
    assert "Access-Control-Allow-Origin" not in untrusted.headers


async def test_preflight_includes_request_id_and_explicit_origin(client: AsyncClient) -> None:
    response = await client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Request-ID",
        },
    )
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert UUID(response.headers["X-Request-ID"])


async def test_unknown_routes_and_methods_use_safe_error_envelopes(client: AsyncClient) -> None:
    missing = await client.get("/api/v1/missing/secret-canary")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"
    assert "secret-canary" not in missing.text
    wrong_method = await client.post("/api/v1/health")
    assert wrong_method.status_code == 405
    assert wrong_method.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


async def test_openapi_preserves_foundation_routes_and_error_models(client: AsyncClient) -> None:
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert {
        "/api/v1/health",
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/api/v1/auth/me",
    }.issubset(schema["paths"])
    error_schema = schema["paths"]["/api/v1/health"]["get"]["responses"]["422"]["content"][
        "application/json"
    ]["schema"]
    assert error_schema["$ref"].endswith("/ErrorResponse")
    assert (await client.get("/docs")).status_code == 200
    assert (await client.get("/redoc")).status_code == 200


async def test_domain_and_unexpected_errors_keep_cors_and_hide_details(
    application: FastAPI, client_factory: ClientFactory
) -> None:
    @application.get("/test-domain-error")
    async def fail_domain() -> None:
        raise DatabaseUnavailableError()

    @application.get("/test-unexpected-error")
    async def fail_unexpected() -> None:
        raise RuntimeError("token-canary confidential-source C:\\private\\internal")

    async with client_factory(application) as client:
        domain = await client.get("/test-domain-error")
        assert domain.status_code == 503
        failure = await client.get(
            "/test-unexpected-error", headers={"Origin": "http://localhost:5173"}
        )
    assert failure.status_code == 500
    assert failure.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert failure.json()["error"]["code"] == "INTERNAL_ERROR"
    assert failure.json()["error"]["request_id"] == failure.headers["X-Request-ID"]
    assert "token-canary" not in failure.text
    assert "Traceback" not in failure.text
    assert "private" not in failure.text


async def test_validation_errors_never_echo_submitted_values(
    application: FastAPI, client_factory: ClientFactory
) -> None:
    class ExampleInput(BaseModel):
        count: int = Field(ge=1)

    @application.post("/test-validation")
    async def validate(payload: ExampleInput) -> ExampleInput:
        return payload

    async with client_factory(application) as client:
        response = await client.post("/test-validation", json={"count": "secret-canary"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "secret-canary" not in response.text
    assert response.json()["error"]["details"]["errors"][0]["location"] == ["body", "count"]


async def test_pagination_contract_and_invalid_page_bounds(
    application: FastAPI, client_factory: ClientFactory
) -> None:
    @application.get("/test-list", response_model=ListResponse[int])
    async def listing(
        request: Request, parameters: Annotated[PaginationParameters, Depends()]
    ) -> ListResponse[int]:
        return list_response(request, [], parameters, total_items=21)

    async with client_factory(application) as client:
        response = await client.get("/test-list?page=2&page_size=20")
        assert response.json()["pagination"] == {
            "page": 2,
            "page_size": 20,
            "total_items": 21,
            "total_pages": 2,
        }
        assert (await client.get("/test-list?page=0")).status_code == 422
        assert (await client.get("/test-list?page_size=101")).status_code == 422


async def test_size_limit_rejects_content_length_before_parsing(
    client_factory: ClientFactory,
) -> None:
    application = create_app(
        Settings(_env_file=None, max_upload_size_mb=1, max_file_size_mb=1),
        configure_app_logging=False,
    )
    async with client_factory(application) as client:
        response = await client.post(
            "/test",
            content=b"x",
            headers={"Content-Length": str(2 * 1024 * 1024), "Origin": "http://localhost:5173"},
        )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "UPLOAD_TOO_LARGE"
    assert response.headers["Access-Control-Allow-Origin"] == "http://localhost:5173"


async def test_size_limit_counts_streams_without_content_length() -> None:
    application = create_app(
        Settings(_env_file=None, max_upload_size_mb=1, max_file_size_mb=1),
        configure_app_logging=False,
    )

    @application.post("/test-stream")
    async def consume(request: Request) -> dict[str, int]:
        return {"size": len(await request.body())}

    async def chunks() -> AsyncIterator[bytes]:
        yield b"x" * (700 * 1024)
        yield b"x" * (700 * 1024)

    async with application.router.lifespan_context(application):
        async with AsyncClient(
            transport=ASGITransport(app=application), base_url="http://testserver"
        ) as client:
            response = await client.post("/test-stream", content=chunks())
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "UPLOAD_TOO_LARGE"


@pytest.mark.parametrize("value", ["-1", "invalid"])
async def test_invalid_content_length_is_a_safe_client_error(
    client: AsyncClient, value: str
) -> None:
    response = await client.get("/api/v1/health", headers={"Content-Length": value})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"

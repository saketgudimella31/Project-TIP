import json
import logging
from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core.logging import SafeJsonFormatter, correlation_id_context, request_id_context


def test_structured_logging_discards_untrusted_messages_and_extras() -> None:
    record = logging.LogRecord(
        "tip.test",
        logging.ERROR,
        "private-path",
        1,
        "Bearer token-canary password=secret-canary",
        (),
        None,
    )
    record.__dict__.update(
        event="request_failed",
        error_code="INTERNAL_ERROR",
        authorization="token-canary",
        prompt="confidential-source",
        database_url="credential-canary",
        http_status=500,
    )
    encoded = SafeJsonFormatter().format(record)
    assert not any(
        secret in encoded for secret in ("canary", "confidential-source", "private-path")
    )
    payload = json.loads(encoded)
    assert payload["event"] == "request_failed"
    assert payload["http_status"] == 500
    assert payload["error_code"] == "INTERNAL_ERROR"


def test_structured_logging_attaches_context_and_drops_exception_text() -> None:
    request_token = request_id_context.set("request-reference")
    correlation_token = correlation_id_context.set("correlation-reference")
    try:
        try:
            raise RuntimeError("exception-secret-canary")
        except RuntimeError as exception:
            record = logging.LogRecord(
                "tip.test",
                logging.ERROR,
                "",
                0,
                "",
                (),
                (type(exception), exception, exception.__traceback__),
            )
        payload = SafeJsonFormatter().format(record)
        assert "exception-secret-canary" not in payload
        assert json.loads(payload)["request_id"] == "request-reference"
        assert json.loads(payload)["correlation_id"] == "correlation-reference"
    finally:
        request_id_context.reset(request_token)
        correlation_id_context.reset(correlation_token)


async def test_request_logs_include_valid_project_job_and_integration_context(
    client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    project_id, job_id = str(uuid4()), str(uuid4())
    with caplog.at_level(logging.INFO, logger="tip.requests"):
        await client.get("/api/v1/projects/" + project_id)
        await client.get("/api/v1/jobs/" + job_id)
        await client.post("/api/v1/integrations/jira/test-connection")
        await client.post("/api/v1/integrations/test-management/qtest/test-connection")
    records = [record for record in caplog.records if record.name == "tip.requests"]
    assert getattr(records[0], "project_id", None) == project_id
    assert getattr(records[1], "job_id", None) == job_id
    assert getattr(records[2], "integration", None) == "jira"
    assert getattr(records[3], "integration", None) == "qtest"


async def test_request_logs_do_not_include_unvalidated_ids_or_headers(
    client: AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="tip.requests"):
        await client.get(
            "/api/v1/projects/secret-canary?token=secret-canary",
            headers={"Authorization": "Bearer secret-canary"},
        )
    records = [record for record in caplog.records if record.name == "tip.requests"]
    assert len(records) == 1
    assert getattr(records[0], "project_id", None) is None
    assert "secret-canary" not in SafeJsonFormatter().format(records[0])

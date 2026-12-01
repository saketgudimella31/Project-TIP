from pathlib import Path

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from scripts.run_demo import demo_settings
from scripts.smoke_demo import SmokeFailure, validate_target, verify_mock_target

from app.core.constants import Environment


def test_demo_is_explicit_test_mode_and_forces_external_adapters_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JIRA_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "internal_openai")
    monkeypatch.setenv("EMBEDDINGS_ENABLED", "true")
    settings = demo_settings(tmp_path)
    assert settings.app_env == Environment.TEST
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value().startswith("sqlite+aiosqlite:")
    assert settings.llm_provider == "mock" and not settings.jira_enabled
    assert (
        not settings.embeddings_enabled
        and not settings.github_enabled
        and not settings.gitlab_enabled
    )


async def test_integration_slots_do_not_claim_live_connectivity(client: AsyncClient) -> None:
    response = await client.get("/api/v1/integrations")
    assert response.status_code == 200
    data = response.json()["data"]
    assert {item["provider"] for item in data} == {
        "llm",
        "jira",
        "embeddings",
        "github",
        "gitlab",
        "qtest",
        "tosca",
    }
    assert not any(item["connected"] for item in data)


@pytest.mark.parametrize(
    "target",
    [
        "https://example.test",
        "http://127.0.0.1:8001/api/v1",
        "http://user:password@127.0.0.1:8001",
        "http://127.0.0.1:8001?token=value",
        "http://127.0.0.1:80",
    ],
)
def test_smoke_requires_an_explicit_loopback_origin(target: str) -> None:
    with pytest.raises(SmokeFailure):
        validate_target(target)
    assert validate_target("http://127.0.0.1:8001/") == "http://127.0.0.1:8001"


async def test_smoke_refuses_live_integrations_before_mutations() -> None:
    requests: list[Request] = []

    def respond(request: Request) -> Response:
        requests.append(request)
        if request.url.path.endswith("/health/live"):
            return Response(
                200, json={"data": {"service": "Test Intelligence Platform - Mock Demo"}}
            )
        return Response(200, json={"data": [{"mode": "live", "connected": False}]})

    async with AsyncClient(
        base_url="http://127.0.0.1:8001", transport=MockTransport(respond)
    ) as client:
        with pytest.raises(SmokeFailure, match="live or connected"):
            await verify_mock_target(client)
    assert len(requests) == 2 and all(request.method == "GET" for request in requests)

import pytest


@pytest.fixture(autouse=True)
def synthetic_integration_credentials(monkeypatch):
    # Existing integration tests supply mock gateways rather than interactive sessions.
    # Session-auth tests explicitly enable the production default.
    monkeypatch.setenv("TIP_REQUIRE_CONNECTION_SESSIONS", "false")
    monkeypatch.setenv("TIP_GATEWAY_MODELS_FILE", "")
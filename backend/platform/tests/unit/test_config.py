from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.core.constants import Environment


def test_local_defaults_do_not_require_external_configuration() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_env == Environment.LOCAL
    assert settings.database_url is None
    assert settings.llm_provider == "mock"
    assert not any((settings.jira_enabled, settings.github_enabled, settings.gitlab_enabled))
    assert settings.jira_base_url == "https://enterprise-jira.onefiserv.net"
    assert not settings.auth_enabled


def test_environment_accepts_comma_separated_lists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "http://localhost:5173, https://tip.example.test")
    monkeypatch.setenv("ALLOWED_FILE_EXTENSIONS", ".py,.json")
    settings = Settings(_env_file=None)
    assert settings.cors_allowed_origins == ["http://localhost:5173", "https://tip.example.test"]
    assert settings.allowed_file_extensions == [".py", ".json"]


def test_json_list_is_also_supported() -> None:
    settings = Settings(_env_file=None, cors_allowed_origins='["http://localhost:5173/"]')
    assert settings.cors_allowed_origins == ["http://localhost:5173"]


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.test",
        "https://name:password@example.test",
        "https://example.test/path",
    ],
)
def test_unsafe_origins_are_rejected(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_allowed_origins=[origin], cors_allow_credentials=True)


@pytest.mark.parametrize("environment", ["production", "staging"])
def test_development_identity_is_not_available_in_deployed_environments(environment: str) -> None:
    with pytest.raises(ValidationError, match="AUTH_ENABLED"):
        Settings(_env_file=None, app_env=environment)


def test_production_debug_is_rejected() -> None:
    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(_env_file=None, app_env="production", auth_enabled=True, debug=True)


def test_sql_echo_is_rejected_even_in_development() -> None:
    with pytest.raises(ValidationError, match="DATABASE_ECHO"):
        Settings(_env_file=None, database_echo=True)


def test_sqlite_is_allowed_only_for_isolated_tests() -> None:
    url = SecretStr("sqlite+aiosqlite:///:memory:")
    with pytest.raises(ValidationError, match="test-only"):
        Settings(_env_file=None, database_url=url)
    assert Settings(_env_file=None, app_env="test", database_url=url).database_url == url


def test_sql_server_url_and_secrets_are_not_in_settings_repr() -> None:
    url = "mssql+aioodbc://user:credential-canary@server/tip?driver=ODBC+Driver+18+for+SQL+Server"
    settings = Settings(_env_file=None, database_url=url, llm_api_key="token-canary")
    assert settings.database_url is not None
    assert settings.database_url.get_secret_value() == url
    assert "credential-canary" not in repr(settings)
    assert "token-canary" not in settings.model_dump_json()


@pytest.mark.parametrize("query", ["Encrypt=no", "TrustServerCertificate=yes"])
def test_production_sql_server_cannot_disable_transport_security(query: str) -> None:
    url = f"mssql+aioodbc://user:secret@server/tip?driver=ODBC+Driver+18+for+SQL+Server&{query}"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", auth_enabled=True, database_url=url)


def test_invalid_database_configuration_does_not_render_the_credential() -> None:
    with pytest.raises(ValidationError) as captured:
        Settings(_env_file=None, database_url="credential-canary")
    assert "credential-canary" not in str(captured.value)


def test_threshold_order_is_validated() -> None:
    with pytest.raises(ValidationError, match="threshold"):
        Settings(_env_file=None, duplicate_review_threshold=0.95, duplicate_high_threshold=0.90)


def test_example_configuration_loads_without_secrets() -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    settings = Settings(_env_file=example)
    assert settings.database_url is None
    assert settings.embedding_dimension is None
    assert settings.jira_service_account_token is None

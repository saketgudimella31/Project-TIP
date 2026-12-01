import json
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.constants import Environment, Role

StringList = Annotated[list[str], NoDecode]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
    )

    app_name: str = "Test Intelligence Platform"
    app_env: Environment = Environment.LOCAL
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    docs_enabled: bool = True

    database_url: SecretStr | None = Field(default=None, repr=False)
    database_echo: bool = False
    database_pool_size: int = Field(default=5, ge=1, le=100)
    database_max_overflow: int = Field(default=10, ge=0, le=100)
    database_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)
    database_pool_recycle_seconds: int = Field(default=1800, ge=60)
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=30)
    readiness_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    cors_allowed_origins: StringList = Field(default_factory=lambda: ["http://localhost:5173"])
    cors_allow_credentials: bool = False
    max_upload_size_mb: int = Field(default=100, ge=1, le=1024)
    max_file_size_mb: int = Field(default=20, ge=1, le=1024)
    max_archive_files: int = Field(default=5000, ge=1, le=100000)
    max_archive_extracted_size_mb: int = Field(default=500, ge=1, le=10240)
    max_archive_compression_ratio: float = Field(default=100, ge=1, le=1000)
    max_upload_chunk_size_mb: int = Field(default=4, ge=1, le=20)
    max_chunks_per_file: int = Field(default=1000, ge=1, le=10000)
    max_upload_parts: int = Field(default=20000, ge=1, le=100000)
    upload_session_ttl_hours: int = Field(default=24, ge=1, le=168)
    upload_cleanup_interval_seconds: float = Field(default=60, ge=1, le=3600)
    ingestion_workers: int = Field(default=1, ge=1, le=4)
    job_queue_capacity: int = Field(default=100, ge=1, le=1000)
    job_shutdown_timeout_seconds: float = Field(default=5, gt=0, le=30)
    repository_timeout_seconds: float = Field(default=30, gt=0, le=120)
    repository_max_retries: int = Field(default=2, ge=0, le=5)
    repository_max_entries: int = Field(default=5000, ge=1, le=100000)
    repository_max_requests: int = Field(default=200, ge=1, le=1000)
    repository_response_limit_mb: int = Field(default=32, ge=1, le=100)
    allowed_file_extensions: StringList = Field(
        default_factory=lambda: [
            ".py",
            ".json",
            ".yaml",
            ".yml",
            ".xml",
            ".sql",
            ".md",
            ".txt",
            ".toml",
            ".ini",
            ".cfg",
            ".properties",
        ]
    )
    storage_path: str = "storage"

    auth_enabled: bool = False
    development_user_id: str = Field(default="local-developer", min_length=1, max_length=256)
    development_user_name: str = Field(default="Local Developer", min_length=1, max_length=200)
    development_user_role: Role = Role.ADMIN

    jira_enabled: bool = False
    jira_base_url: str = "https://enterprise-jira.onefiserv.net"
    jira_api_version: Literal["2", "3"] = "3"
    jira_auth_type: Literal["service_account", "bearer_token"] = "service_account"
    jira_service_account_username: SecretStr | None = Field(default=None, repr=False)
    jira_service_account_token: SecretStr | None = Field(default=None, repr=False)
    jira_bearer_token: SecretStr | None = Field(default=None, repr=False)
    jira_request_timeout_seconds: float = Field(default=30, gt=0, le=300)
    jira_max_results_per_request: int = Field(default=100, ge=1, le=100)
    jira_max_retries: int = Field(default=2, ge=0, le=5)
    jira_max_pages: int = Field(default=20, ge=1, le=100)
    jira_epic_issue_type_id: str = Field(default="", max_length=100, pattern=r"^[0-9]*$")
    jira_summary_field: str = "summary"
    jira_description_field: str = "description"
    jira_acceptance_criteria_field: str = ""
    jira_requirement_type_field: str = ""
    jira_external_test_case_field: str = ""
    jira_business_priority_field: str = ""
    jira_component_field: str = ""

    github_enabled: bool = False
    github_base_url: str = "https://api.github.com"
    github_token: SecretStr | None = Field(default=None, repr=False)
    gitlab_enabled: bool = False
    gitlab_base_url: str = ""
    gitlab_token: SecretStr | None = Field(default=None, repr=False)

    llm_provider: Literal["mock", "internal_openai"] = "mock"
    llm_base_url: str = ""
    llm_api_key: SecretStr | None = Field(default=None, repr=False)
    llm_model: str = ""
    llm_model_version: str = ""
    llm_max_input_tokens: int = Field(default=12000, ge=256, le=1000000)
    llm_max_output_tokens: int = Field(default=4000, ge=128, le=100000)
    llm_token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    analysis_chunk_characters: int = Field(default=6000, ge=256, le=20000)
    analysis_max_files: int = Field(default=500, ge=1, le=5000)
    llm_timeout_seconds: float = Field(default=120, gt=0, le=600)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_structured_output_enabled: bool = True
    embeddings_enabled: bool = False
    embedding_model: str = ""
    embedding_model_version: str = ""
    comparison_max_items: int = Field(default=200, ge=1, le=1000)
    traceability_threshold: float = Field(default=0.75, ge=0, le=1)
    test_case_import_max_rows: int = Field(default=2000, ge=1, le=10000)
    export_max_records: int = Field(default=1000, ge=1, le=10000)
    export_max_size_mb: int = Field(default=20, ge=1, le=100)
    qtest_base_url: str = ""
    qtest_token: SecretStr | None = Field(default=None, repr=False)
    tosca_base_url: str = ""
    tosca_token: SecretStr | None = Field(default=None, repr=False)
    embedding_dimension: int | None = Field(default=None, ge=1)
    duplicate_high_threshold: float = Field(default=0.90, ge=0, le=1)
    duplicate_review_threshold: float = Field(default=0.75, ge=0, le=1)

    @field_validator("cors_allowed_origins", "allowed_file_extensions", mode="before")
    @classmethod
    def parse_string_list(cls, value: object) -> object:
        if isinstance(value, str):
            if value.strip().startswith("["):
                return json.loads(value)
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator(
        "database_url",
        "jira_service_account_username",
        "jira_service_account_token",
        "jira_bearer_token",
        "github_token",
        "gitlab_token",
        "llm_api_key",
        "embedding_dimension",
        mode="before",
    )
    @classmethod
    def empty_optional_value(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_prefix(cls, value: str) -> str:
        if not value.startswith("/") or value.endswith("/"):
            raise ValueError("API_V1_PREFIX must start with / and must not end with /.")
        if any(character in value for character in ("?", "#", "{", "}", " ")):
            raise ValueError("API_V1_PREFIX must be a literal URL path.")
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        normalized: list[str] = []
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                "*" in origin
                or parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
                or any(character.isspace() for character in origin)
            ):
                raise ValueError(
                    "CORS origins must be explicit HTTP(S) origins without credentials."
                )
            _ = parsed.port
            normalized.append(origin.rstrip("/"))
        return list(dict.fromkeys(normalized))

    @model_validator(mode="after")
    def validate_safety(self) -> Self:
        development = self.app_env in {Environment.LOCAL, Environment.TEST}
        if not development and not self.auth_enabled:
            raise ValueError("AUTH_ENABLED must be true outside local/test environments.")
        if not development and self.debug:
            raise ValueError("DEBUG must be false outside local/test environments.")
        if self.database_echo:
            raise ValueError("DATABASE_ECHO must remain false to protect confidential SQL data.")
        if self.duplicate_review_threshold > self.duplicate_high_threshold:
            raise ValueError("The review threshold cannot exceed the high-confidence threshold.")
        if self.max_file_size_mb > self.max_upload_size_mb:
            raise ValueError("MAX_FILE_SIZE_MB cannot exceed MAX_UPLOAD_SIZE_MB.")
        if self.database_url is not None:
            try:
                database = make_url(self.database_url.get_secret_value())
            except ArgumentError:
                raise ValueError(
                    "DATABASE_URL must be a valid SQLAlchemy connection URL."
                ) from None
            if database.drivername == "sqlite+aiosqlite" and self.app_env == Environment.TEST:
                return self
            if database.drivername != "mssql+aioodbc":
                raise ValueError("Runtime persistence requires mssql+aioodbc; SQLite is test-only.")
            query = {key.lower(): value for key, value in database.query.items()}
            if "odbc_connect" in query or not database.host or not database.database:
                raise ValueError("Use a structured SQL Server URL with a host and database.")
            if "driver" not in query:
                raise ValueError("DATABASE_URL must specify an installed SQL Server ODBC driver.")
            if not development:
                if str(query.get("encrypt", "yes")).lower() not in {"yes", "true", "strict"}:
                    raise ValueError("SQL Server encryption is required outside local/test.")
                if str(query.get("trustservercertificate", "no")).lower() not in {"no", "false"}:
                    raise ValueError(
                        "SQL Server certificate verification is required outside local/test."
                    )
        return self

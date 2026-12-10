import json
from pathlib import Path
from urllib.parse import urlsplit
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_JIRA_BASE_URL = "https://enterprise-jira.onefiserv.net"


class ModelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=200)
    request_model: str | None = Field(default=None, min_length=1, max_length=200)
    input_token_budget: int = Field(ge=1)
    output_token_reserve: int = Field(ge=1)
    output_token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    context_token_limit: int = Field(ge=2)
    supports_temperature: bool = True
    temperature_min: float = Field(default=0, ge=0, le=2, allow_inf_nan=False)
    temperature_max: float = Field(default=2, ge=0, le=2, allow_inf_nan=False)
    temperature_default: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    supports_top_p: bool = False
    top_p_min: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    top_p_max: float = Field(default=1, ge=0, le=1, allow_inf_nan=False)
    reasoning_effort_options: list[Literal["none", "minimal", "low", "medium", "high", "xhigh"]] = Field(default_factory=list)
    verbosity_options: list[Literal["low", "medium", "high"]] = Field(default_factory=list)

    @model_validator(mode="after")
    def capacity(self):
        if self.input_token_budget + self.output_token_reserve > self.context_token_limit:
            raise ValueError("Model input and output budgets exceed its context capacity")
        if self.temperature_min > self.temperature_max:
            raise ValueError("Model temperature minimum exceeds maximum")
        if self.temperature_default is not None and (
            not self.supports_temperature
            or not self.temperature_min <= self.temperature_default <= self.temperature_max
        ):
            raise ValueError("Model temperature default must be supported and within its configured range")
        if self.top_p_min > self.top_p_max:
            raise ValueError("Model top-p minimum exceeds maximum")
        return self


class Settings(BaseSettings):
    # A tuple distinguishes an unset default from an explicitly configured None.
    _configured_temperature: tuple[float | None] | None = PrivateAttr(default=None)

    model_config = SettingsConfigDict(
        env_prefix="TIP_",
        env_file=(Path(__file__).resolve().parents[1] / ".env", ".env"),
        extra="ignore",
    )

    data_dir: Path = Path("./data")
    platform_enabled: bool = False
    platform_env_file: Path = Path(__file__).resolve().parents[1] / ".platform.env"
    graph_backend: Literal["kuzu", "sqlite"] = "sqlite"
    embedding_provider: Literal["hash", "sentence_transformers"] = "hash"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = Field(default=384, ge=32, le=4096)
    rag_chunk_characters: int = Field(default=2000, ge=200, le=10000)
    gateway_url: str = ""
    gateway_model: str = "azure-openai-5-2"
    gateway_output_token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    gateway_models: list[ModelProfile] = Field(default_factory=list)
    gateway_models_file: Path | None = Path(__file__).with_name("model_profiles.json")
    gateway_temperature: float | None = Field(default=0.1, ge=0, le=2, allow_inf_nan=False)
    gateway_top_p: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    gateway_reasoning_effort: str | None = None
    gateway_verbosity: str | None = None
    require_connection_sessions: bool = True
    gateway_headers_json: SecretStr = SecretStr(
        '{"api-key":"{api_key}","Client-Request-Id":"{request_id}",'
        '"Timestamp":"{timestamp}","Authorization":"{signature}",'
        '"Accept":"application/json"}'
    )
    gateway_hmac_secret: SecretStr = SecretStr("")
    gateway_api_key: SecretStr = SecretStr("")
    gateway_app_consumer_key: SecretStr = SecretStr("")
    gateway_signature_template: str = "{api_key}{request_id}{timestamp}{body}"
    gateway_timeout: float = Field(default=180, gt=0, le=600)
    max_model_characters: int = Field(default=300_000, gt=0)
    analysis_cache_enabled: bool = True
    model_input_token_budget: int = Field(default=64_000, ge=1)
    model_output_token_reserve: int = Field(default=12_000, ge=1)
    model_context_token_limit: int | None = Field(default=None, ge=1)
    max_upload_bytes: int = Field(default=5_000_000_000, gt=0)
    max_extracted_bytes: int = Field(default=10_000_000_000, gt=0)
    max_supporting_file_bytes: int = Field(default=50_000_000, gt=0)
    max_files: int = Field(default=500, gt=0)
    max_archive_files: int = Field(default=50_000, gt=0)
    max_archive_entries: int = Field(default=100_000, gt=0)
    max_artifact_characters: int = Field(default=150_000, gt=0)
    max_repository_files: int = Field(default=1_000_000, ge=1, le=1_000_000)
    max_repository_bytes: int = Field(default=10_000_000_000, gt=0)
    max_repository_file_bytes: int = Field(default=100_000_000, gt=0)
    repository_clone_timeout_seconds: int = Field(default=1800, ge=10, le=1800)
    repository_index_batch_files: int = Field(default=100, ge=1, le=2_000)
    max_analysis_files: int = Field(default=100, ge=1, le=100)
    max_analysis_characters: int = Field(default=150_000, gt=0)
    analysis_batch_files: int = Field(default=5, ge=1, le=100)
    analysis_batch_characters: int = Field(default=25_000, gt=0)
    analysis_batch_concurrency: int = Field(default=2, ge=1, le=8)
    max_graph_index_files: int = Field(default=5_000, ge=1)
    max_graph_index_characters: int = Field(default=25_000_000, gt=0)
    max_knowledge_index_files: int = Field(default=500, ge=1)
    max_knowledge_index_characters: int = Field(default=5_000_000, gt=0)
    max_concurrent_tasks: int = Field(default=2, ge=1, le=8)
    repository_hosts: str = (
        "github.com,gitlab.com,bitbucket.org,gitlab.onefiserv.net"
    )
    local_source_root: Path | None = None
    jira_base_url: str = DEFAULT_JIRA_BASE_URL
    jira_email: str = ""
    jira_token: SecretStr = SecretStr("")
    jira_api_version: str = "2"
    jira_auth_method: Literal["auto", "basic", "bearer"] = "bearer"
    jira_acceptance_field: str = ""
    qtest_base_url: str = ""
    # Optional existing RAG service. Its summaries select local source files;
    # they are never substituted for implementation evidence.
    rag_base_url: str = ""

    @field_validator("jira_base_url", mode="before")
    @classmethod
    def default_jira_server(cls, value: object) -> object:
        return value.strip() or DEFAULT_JIRA_BASE_URL if isinstance(value, str) else value

    @field_validator("local_source_root", "gateway_models_file", mode="before")
    @classmethod
    def empty_optional_path(cls, value):
        return None if value == "" else value

    @field_validator("gateway_url", "jira_base_url", "rag_base_url", "qtest_base_url")
    @classmethod
    def safe_service_url(cls, value: str) -> str:
        if not value:
            return value
        url = urlsplit(value)
        if (
            not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or (
                url.scheme != "https"
                and not (
                    url.scheme == "http"
                    and url.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        ):
            raise ValueError("Service URL must be HTTPS (HTTP is allowed on loopback only)")
        return value.rstrip("/")

    def header_templates(self) -> dict[str, str]:
        value = json.loads(self.gateway_headers_json.get_secret_value())
        if not isinstance(value, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in value.items()
        ):
            raise ValueError("TIP_GATEWAY_HEADERS_JSON must be a JSON string-to-string map")
        return value

    def model_profiles(self) -> list[ModelProfile]:
        if "gateway_models" in self.model_fields_set:
            ids = [model.id for model in self.gateway_models]
            if len(ids) != len(set(ids)):
                raise ValueError("Model IDs must be unique")
            return self.gateway_models
        explicit = {"gateway_model", "model_input_token_budget", "model_output_token_reserve", "model_context_token_limit"}
        if not explicit.issubset(self.model_fields_set) or self.model_context_token_limit is None:
            if self.gateway_models_file is None:
                return []
            try:
                entries = json.loads(self.gateway_models_file.read_text(encoding="utf-8"))
                if not isinstance(entries, list):
                    raise ValueError("Expected a model profile array")
                profiles = [ModelProfile.model_validate(entry) for entry in entries]
                if len({profile.id for profile in profiles}) != len(profiles):
                    raise ValueError("Duplicate model IDs")
                return profiles
            except (OSError, ValueError):
                raise ValueError("Configured model profile file is missing or invalid") from None
        return [ModelProfile(
            id=self.gateway_model,
            input_token_budget=self.model_input_token_budget,
            output_token_reserve=self.model_output_token_reserve,
            output_token_parameter=self.gateway_output_token_parameter,
            context_token_limit=self.model_context_token_limit,
            supports_temperature=self.gateway_temperature is not None,
        )]

    def for_analysis(
        self, model: str | None, temperature: float | None, *,
        max_output_tokens: int | None = None, request_timeout_seconds: int | None = None,
        top_p: float | None = None, reasoning_effort: str | None = None,
        verbosity: str | None = None, allow_unverified_parameters: bool = False,
    ) -> "Settings":
        if type(allow_unverified_parameters) is not bool:
            raise ValueError("Manual parameter overrides must be explicitly enabled")
        profiles = self.model_profiles()
        if not profiles and not self.require_connection_sessions and not allow_unverified_parameters and all(value is None for value in (
            model, temperature, max_output_tokens, request_timeout_seconds, top_p, reasoning_effort, verbosity,
        )):
            return self.model_copy()
        default_model = self.gateway_model if any(item.id == self.gateway_model for item in profiles) else (
            profiles[0].id if profiles else None
        )
        profile = next(
            (item for item in profiles if item.id == (model or default_model)),
            None,
        )
        if profile is None:
            raise ValueError("Select an administrator-configured model")
        if max_output_tokens is not None and (
            type(max_output_tokens) is not int or not 1 <= max_output_tokens <= profile.output_token_reserve
        ):
            raise ValueError("Maximum output tokens must be within the selected model's configured output cap")
        if request_timeout_seconds is not None and (
            type(request_timeout_seconds) is not int or not 1 <= request_timeout_seconds <= 600
        ):
            raise ValueError("Request timeout must be between 1 and 600 seconds")
        if top_p is not None and not profile.supports_top_p and not allow_unverified_parameters:
            raise ValueError("Top-p is not enabled for the selected model")
        selected_top_p = top_p if top_p is not None else (self.gateway_top_p if profile.supports_top_p else None)
        if selected_top_p is not None and not (
            profile.top_p_min <= selected_top_p <= profile.top_p_max
        ):
            raise ValueError("Top-p is outside the selected model's configured range")
        if reasoning_effort is not None and reasoning_effort not in profile.reasoning_effort_options and not (
            allow_unverified_parameters and reasoning_effort in {"none", "minimal", "low", "medium", "high", "xhigh"}
        ):
            raise ValueError("Reasoning effort is not enabled for the selected model or value")
        if verbosity is not None and verbosity not in profile.verbosity_options and not (
            allow_unverified_parameters and verbosity in {"low", "medium", "high"}
        ):
            raise ValueError("Response verbosity is not enabled for the selected model or value")
        selected_reasoning = reasoning_effort if reasoning_effort is not None else self.gateway_reasoning_effort
        selected_verbosity = verbosity if verbosity is not None else self.gateway_verbosity
        if temperature is not None and not profile.supports_temperature and not allow_unverified_parameters:
            raise ValueError("The selected model does not support temperature")
        configured_temperature = (self.gateway_temperature if self._configured_temperature is None
                                  else self._configured_temperature[0])
        default_temperature = (profile.temperature_default if profile.temperature_default is not None
                               else configured_temperature)
        selected_temperature = temperature if temperature is not None else (default_temperature if profile.supports_temperature else None)
        if selected_temperature is not None and not (
            profile.temperature_min <= selected_temperature <= profile.temperature_max
        ):
            raise ValueError("Temperature is outside the selected model's configured range")
        selected = self.model_copy(update={
            "gateway_model": profile.request_model or profile.id,
            "gateway_output_token_parameter": profile.output_token_parameter,
            "gateway_models": profiles,
            "model_input_token_budget": profile.input_token_budget,
            "model_output_token_reserve": max_output_tokens if max_output_tokens is not None else profile.output_token_reserve,
            "model_context_token_limit": profile.context_token_limit,
            "gateway_timeout": request_timeout_seconds if request_timeout_seconds is not None else self.gateway_timeout,
            "gateway_top_p": selected_top_p,
            "gateway_reasoning_effort": selected_reasoning if selected_reasoning in profile.reasoning_effort_options or (
                allow_unverified_parameters and reasoning_effort is not None
            ) else None,
            "gateway_verbosity": selected_verbosity if selected_verbosity in profile.verbosity_options or (
                allow_unverified_parameters and verbosity is not None
            ) else None,
            "gateway_temperature": selected_temperature,
        })
        selected._configured_temperature = (configured_temperature,)
        return selected

    def generation_parameters(self) -> dict[str, float | str]:
        # for_analysis resolves capabilities and explicit manual overrides before serialization.
        return {key: value for key, value in {
            "temperature": self.gateway_temperature,
            "top_p": self.gateway_top_p,
            "reasoning_effort": self.gateway_reasoning_effort,
            "verbosity": self.gateway_verbosity,
        }.items() if value is not None}

    @property
    def gateway_auth_configured(self) -> bool:
        return bool(
            self.gateway_signing_key()
            and self.gateway_hmac_secret.get_secret_value()
            and self.gateway_signature_template
        )

    def gateway_signing_key(self) -> str:
        consumer_key = self.gateway_app_consumer_key.get_secret_value()
        api_key = self.gateway_api_key.get_secret_value()
        if consumer_key and api_key and consumer_key != api_key:
            raise ValueError(
                "TIP_GATEWAY_API_KEY and TIP_GATEWAY_APP_CONSUMER_KEY must match: "
                "the Postman script sets apiKey from AppConsumerKey"
            )
        return consumer_key or api_key

import asyncio
import json
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.core.domain_errors import (
    LLMConfigurationError,
    LLMResponseValidationError,
    LLMUnavailableError,
)
from app.integrations.llm.base import ModelMetadata, ProviderHealth


class InternalOpenAICompatibleProvider:
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.settings = settings
        self.client = client

    def validate_configuration(self) -> None:
        parsed = urlsplit(self.settings.llm_base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not self.settings.llm_model
            or parsed.hostname == "openai.com"
            or parsed.hostname.endswith(".openai.com")
            or not self.settings.llm_structured_output_enabled
        ):
            raise LLMConfigurationError()

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(
            provider="internal_openai",
            model_identifier=self.settings.llm_model or "unconfigured",
            model_version=self.settings.llm_model_version or "unversioned",
            mode="live",
        )

    async def request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> object:
        self.validate_configuration()
        headers = {"Accept": "application/json"}
        if self.settings.llm_api_key is not None:
            headers["Authorization"] = "Bearer " + self.settings.llm_api_key.get_secret_value()
        for attempt in range(self.settings.llm_max_retries + 1):
            try:
                async with self.client.stream(
                    method,
                    self.settings.llm_base_url.rstrip("/") + path,
                    headers=headers,
                    json=payload,
                    follow_redirects=False,
                    timeout=self.settings.llm_timeout_seconds,
                ) as response:
                    if response.status_code in {401, 403}:
                        raise LLMConfigurationError()
                    if response.status_code == 429 or response.status_code >= 500:
                        if attempt == self.settings.llm_max_retries:
                            raise LLMUnavailableError()
                    elif response.status_code >= 300:
                        raise LLMConfigurationError()
                    else:
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            data.extend(chunk)
                            if len(data) > 2 * 1024 * 1024:
                                raise LLMResponseValidationError()
                        try:
                            return json.loads(data)
                        except (ValueError, UnicodeDecodeError):
                            raise LLMResponseValidationError() from None
            except httpx.HTTPError:
                if attempt == self.settings.llm_max_retries:
                    raise LLMUnavailableError() from None
            await asyncio.sleep(0.1 * 2**attempt)
        raise LLMUnavailableError()

    async def health(self) -> ProviderHealth:
        await self.request("GET", "/models")
        return ProviderHealth(
            provider="internal_openai",
            mode="live",
            configured=True,
            connected=True,
            message="Configured internal model API responded.",
        )

    async def generate(
        self,
        system: str,
        payload: dict[str, Any],
        schema: dict[str, Any],
        task: str,
        repair: bool = False,
    ) -> object:
        if repair:
            system += (
                " The previous output was invalid. "
                "Regenerate valid JSON using only supplied evidence."
            )
        body = {
            "model": self.settings.llm_model,
            self.settings.llm_token_parameter: self.settings.llm_max_output_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=True)},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": task, "strict": True, "schema": schema},
            },
        }
        response = await self.request("POST", "/chat/completions", body)
        try:
            if not isinstance(response, dict):
                raise ValueError()
            choice = response["choices"][0]
            if choice.get("finish_reason") not in {"stop", None}:
                raise ValueError()
            return json.loads(choice["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMResponseValidationError() from None

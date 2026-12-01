import hashlib
import math
import re
from typing import Protocol

from app.core.config import Settings
from app.core.domain_errors import LLMConfigurationError, LLMResponseValidationError
from app.integrations.llm.base import ModelMetadata
from app.integrations.llm.internal_openai import InternalOpenAICompatibleProvider
from app.services.file_security import PatternSecretRedactor


class EmbeddingProvider(Protocol):
    @property
    def metadata(self) -> ModelMetadata: ...
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class MockEmbeddingProvider:
    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(
            provider="mock", model_identifier=type(self).__name__, model_version="1", mode="mock"
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        result = []
        for text in texts:
            vector = [0.0] * 256
            for token in re.findall(r"\w+", text.casefold()):
                index = int.from_bytes(hashlib.sha256(token.encode()).digest()[:4]) % len(vector)
                vector[index] += 1
            magnitude = math.sqrt(sum(value * value for value in vector)) or 1
            result.append([value / magnitude for value in vector])
        return result


class InternalEmbeddingProvider:
    def __init__(self, settings: Settings, provider: InternalOpenAICompatibleProvider) -> None:
        self.settings = settings
        self.provider = provider

    @property
    def metadata(self) -> ModelMetadata:
        return ModelMetadata(
            provider="internal_openai",
            model_identifier=self.settings.embedding_model or "unconfigured",
            model_version=self.settings.embedding_model_version or "unversioned",
            mode="live",
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.settings.embedding_model:
            raise LLMConfigurationError()
        redactor = PatternSecretRedactor()
        response = await self.provider.request(
            "POST",
            "/embeddings",
            {
                "model": self.settings.embedding_model,
                "input": [redactor.redact(text[:12000]).text for text in texts],
            },
        )
        try:
            if not isinstance(response, dict) or not isinstance(response.get("data"), list):
                raise ValueError()
            values = sorted(response["data"], key=lambda value: value["index"])
            if [value["index"] for value in values] != list(range(len(texts))):
                raise ValueError()
            vectors = [[float(number) for number in value["embedding"]] for value in values]
            dimensions = {len(vector) for vector in vectors}
            if (
                len(dimensions) != 1
                or 0 in dimensions
                or any(not math.isfinite(number) for vector in vectors for number in vector)
            ):
                raise ValueError()
            if self.settings.embedding_dimension and dimensions != {
                self.settings.embedding_dimension
            }:
                raise ValueError()
            return vectors
        except (ValueError, KeyError, TypeError):
            raise LLMResponseValidationError() from None

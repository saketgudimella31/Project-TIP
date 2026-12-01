from typing import Any, Literal, Protocol

from pydantic import BaseModel


class ModelMetadata(BaseModel):
    provider: str
    model_identifier: str
    model_version: str
    mode: Literal["mock", "live"]


class ProviderHealth(BaseModel):
    provider: str
    mode: Literal["mock", "live", "disabled"]
    configured: bool
    connected: bool
    message: str


class LLMProvider(Protocol):
    @property
    def metadata(self) -> ModelMetadata: ...

    async def generate(
        self,
        system: str,
        payload: dict[str, Any],
        schema: dict[str, Any],
        task: str,
        repair: bool = False,
    ) -> object: ...

    async def health(self) -> ProviderHealth: ...

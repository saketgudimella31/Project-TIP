from typing import Protocol

from app.integrations.llm.base import ProviderHealth
from app.schemas.test_case import TestCaseContent


class TestManagementProvider(Protocol):
    async def health(self) -> ProviderHealth: ...
    async def test_cases(self) -> list[TestCaseContent]: ...


class MockTestManagementProvider:
    def __init__(self, name: str) -> None:
        self.name = name

    async def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            mode="mock",
            configured=False,
            connected=False,
            message=(
                "Test API linked (mock adapter); "
                "live endpoint and approved access are not configured."
            ),
        )

    async def test_cases(self) -> list[TestCaseContent]:
        return []

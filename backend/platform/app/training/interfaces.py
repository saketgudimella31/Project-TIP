from typing import Any, Protocol


class DatasetValidator(Protocol):
    def validate(self, records: list[dict[str, Any]]) -> list[str]: ...


class DatasetExportProvider(Protocol):
    def render(self, dataset_version: str, records: list[dict[str, Any]]) -> str: ...


class FineTuningExecutor(Protocol):
    async def train(self, approved_dataset_reference: str, base_model: str) -> str: ...


class ModelEvaluator(Protocol):
    async def evaluate(
        self, model_version: str, approved_evaluation_dataset: str
    ) -> dict[str, float]: ...


class ModelRegistry(Protocol):
    async def register(self, model_version: str, evaluation: dict[str, float]) -> None: ...


class ApprovedModelDeployment(Protocol):
    async def deploy(self, approved_model_version: str) -> None: ...

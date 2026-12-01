import copy
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.domain_errors import LLMResponseValidationError
from app.integrations.llm.base import LLMProvider


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(schema)

    def visit(node: object) -> None:
        if isinstance(node, dict):
            node.pop("default", None)
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"])
            for child in node.values():
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(result)
    return result


async def validated_generation[ModelT: BaseModel](
    provider: LLMProvider,
    model: type[ModelT],
    system: str,
    payload: dict[str, Any],
    task: str,
    evidence_validator: Callable[[ModelT], None] | None = None,
) -> tuple[ModelT, int]:
    for attempt in range(2):
        try:
            raw = await provider.generate(
                system,
                payload,
                strict_schema(model.model_json_schema()),
                task,
                repair=bool(attempt),
            )
            parsed = model.model_validate(raw)
            if evidence_validator is not None:
                evidence_validator(parsed)
            return parsed, attempt
        except (ValidationError, LLMResponseValidationError):
            if attempt:
                raise LLMResponseValidationError() from None
    raise LLMResponseValidationError()

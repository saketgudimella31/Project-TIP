from typing import Literal

from pydantic import BaseModel, Field


class HealthStatus(BaseModel):
    status: Literal["UP", "READY"]
    service: str
    version: str
    checks: dict[str, str] = Field(default_factory=dict)

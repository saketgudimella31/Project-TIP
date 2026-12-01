from typing import Protocol

from pydantic import BaseModel, Field


class Component(BaseModel):
    kind: str
    name: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    details: dict[str, object] = Field(default_factory=dict)


class AnalysisResult(BaseModel):
    language: str
    components: list[Component] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class SourceAnalyzer(Protocol):
    def analyze(self, content: str, relative_path: str) -> AnalysisResult: ...

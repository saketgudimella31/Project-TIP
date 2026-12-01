from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.requirement_types import GenerationMethod, Priority
from app.schemas.common import PaginationParameters


class CoverageFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    priority: Priority | None = None
    module: str | None = Field(default=None, max_length=200)
    source: GenerationMethod | None = None


class CoverageGroup(BaseModel):
    approved_requirements: int
    covered_requirements: int
    coverage_percentage: float | None


class CoverageMetrics(BaseModel):
    status: Literal["CALCULATED", "NOT_CALCULABLE"]
    total_approved_requirements: int
    covered_requirements: int
    uncovered_requirements: int
    coverage_percentage: float | None
    requirements_with_automated_tests: int
    automation_coverage_percentage: float | None
    by_priority: dict[str, CoverageGroup]
    by_module: dict[str, CoverageGroup]
    by_source: dict[str, CoverageGroup]
    pending_suggested_mappings: int
    rejected_mappings: int
    stale_mappings: int
    uncovered_requirement_ids: list[UUID]
    mapping_criteria: str
    coverage_version: str


class CoverageRead(BaseModel):
    id: UUID
    project_id: UUID
    job_id: UUID
    calculated_at: AwareDatetime
    filters: CoverageFilters
    metrics: CoverageMetrics


class UncoveredQuery(CoverageFilters, PaginationParameters):
    sort_by: Literal["title", "created_at"] = "title"
    sort_order: Literal["asc", "desc"] = "asc"

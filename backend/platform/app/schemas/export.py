from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.quality_types import MappingStatus
from app.core.requirement_types import RequirementStatus
from app.schemas.common import PaginationParameters
from app.schemas.coverage import CoverageFilters


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["JSON", "CSV"] = "JSON"
    resource: Literal["requirements", "test_cases", "traceability", "coverage"] = "requirements"
    filters: CoverageFilters = Field(default_factory=CoverageFilters)
    requirement_status: RequirementStatus | None = None
    mapping_status: MappingStatus | None = None


class ExportRead(BaseModel):
    id: UUID
    project_id: UUID
    job_id: UUID
    status: str
    format: str
    resource: str
    metadata: dict[str, Any]
    content_hash: str | None
    download_available: bool
    created_at: AwareDatetime


class ExportQuery(PaginationParameters):
    format: Literal["JSON", "CSV"] | None = None
    resource: Literal["requirements", "test_cases", "traceability", "coverage"] | None = None
    sort_order: Literal["asc", "desc"] = "desc"

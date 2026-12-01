from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.quality_types import MappingStatus
from app.schemas.common import PaginationParameters


class TraceabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_ids: list[UUID] = Field(default_factory=list, max_length=200)
    test_case_ids: list[UUID] = Field(default_factory=list, max_length=200)


class ManualMappingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_id: UUID
    test_case_id: UUID
    requirement_version: int = Field(ge=1)
    test_case_version: int = Field(ge=1)
    notes: str = Field(default="", max_length=4000)


class MappingReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    decision: Literal["APPROVE", "REJECT"]
    notes: str = Field(default="", max_length=4000)


class MappingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    requirement_id: UUID
    test_case_id: UUID
    mapping_method: str
    similarity_score: float | None
    mapping_evidence: dict[str, object]
    ai_suggested: bool
    approval_status: MappingStatus
    reviewer_id: UUID | None
    reviewed_at: AwareDatetime | None
    notes: str
    requirement_version: int
    test_case_version: int
    model_identifier: str | None
    model_version: str | None
    version: int
    created_at: AwareDatetime


class MappingQuery(PaginationParameters):
    requirement_id: UUID | None = None
    test_case_id: UUID | None = None
    approval_status: MappingStatus | None = None
    sort_by: Literal["created_at", "similarity_score"] = "created_at"
    sort_order: Literal["asc", "desc"] = "desc"

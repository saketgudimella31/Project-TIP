from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas.common import PaginationParameters


class MatchReviewStatus(StrEnum):
    PENDING_REVIEW = "PENDING_REVIEW"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    STALE = "STALE"


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_ids: list[UUID] = Field(default_factory=list, max_length=200)
    include_jira: bool = True


class MatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    source_requirement_id: UUID
    candidate_requirement_id: UUID | None
    jira_item_id: UUID | None
    comparison_source: str
    match_method: str
    similarity_score: float
    explanation: str
    suggested_decision: str
    review_status: MatchReviewStatus
    reviewer_decision: str | None
    reviewer_id: UUID | None
    reviewed_at: AwareDatetime | None
    notes: str
    source_version: int
    candidate_version: int
    model_identifier: str
    model_version: str
    version: int
    created_at: AwareDatetime


class MatchReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    decision: Literal["CONFIRM", "REJECT"]
    notes: str = Field(default="", max_length=4000)


class MatchQuery(PaginationParameters):
    requirement_id: UUID | None = None
    review_status: MatchReviewStatus | None = None
    minimum_score: float = Field(default=0, ge=0, le=1)
    sort_by: Literal["similarity_score", "created_at"] = "similarity_score"
    sort_order: Literal["asc", "desc"] = "desc"

from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas.common import PaginationParameters
from app.schemas.requirement import ShortText


class GapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_id: UUID
    expected_requirement_version: int = Field(ge=1)


class GapCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirement_id: UUID
    title: str = Field(min_length=1, max_length=300)
    scenario: str = Field(min_length=1, max_length=8000)
    rationale: str = Field(min_length=1, max_length=4000)
    steps: list[ShortText] = Field(min_length=1, max_length=30)
    expected_result: str = Field(min_length=1, max_length=4000)
    confidence_score: float = Field(ge=0, le=1)
    cited_test_case_ids: list[UUID] = Field(default_factory=list, max_length=100)
    uncertainty_notes: list[ShortText] = Field(default_factory=list, max_length=30)


class GapOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suggestions: list[GapCandidate] = Field(max_length=30)


class GapRead(GapCandidate):
    id: UUID
    project_id: UUID
    requirement_version: int
    mapped_test_versions: dict[str, int]
    review_status: Literal["SUGGESTED", "APPROVED", "REJECTED", "STALE"]
    reviewer_id: UUID | None
    reviewed_at: AwareDatetime | None
    notes: str
    model_identifier: str
    model_version: str
    prompt_version: str
    generation_mode: Literal["mock", "live"]
    version: int
    created_at: AwareDatetime


class GapReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    decision: Literal["APPROVE", "REJECT"]
    notes: str = Field(default="", max_length=4000)


class GapQuery(PaginationParameters):
    requirement_id: UUID | None = None
    review_status: Literal["SUGGESTED", "APPROVED", "REJECTED"] | None = None
    sort_order: Literal["asc", "desc"] = "desc"


class TrainingRecordCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_kind: Literal["REQUIREMENT", "TRACEABILITY", "GAP_SUGGESTION"]
    source_id: UUID
    source_version: int = Field(ge=1)
    dataset_version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
    corrected_output: dict[str, Any] | None = None
    notes: str = Field(default="", max_length=4000)


class TrainingReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    decision: Literal["APPROVE", "REJECT"]
    quality_confirmed: bool = False
    redaction_confirmed: bool = False
    notes: str = Field(default="", max_length=4000)


class TrainingRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    source_kind: str
    source_id: UUID
    source_version: int
    input_evidence: dict[str, Any]
    original_output: dict[str, Any]
    corrected_output: dict[str, Any]
    dataset_version: str
    reviewer_approved: bool
    data_quality_status: str
    redaction_status: str
    export_status: str
    reviewer_id: UUID | None
    reviewed_at: AwareDatetime | None
    notes: str
    version: int
    created_at: AwareDatetime


class TrainingQuery(PaginationParameters):
    dataset_version: str | None = Field(default=None, max_length=100)
    data_quality_status: Literal["PENDING", "APPROVED", "REJECTED"] | None = None
    source_kind: Literal["REQUIREMENT", "TRACEABILITY", "GAP_SUGGESTION"] | None = None
    sort_order: Literal["asc", "desc"] = "desc"


class DatasetExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_version: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")

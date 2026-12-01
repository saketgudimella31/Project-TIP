from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.requirement_types import GenerationMethod, Priority, RequirementStatus, ReviewAction
from app.schemas.common import PaginationParameters

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
TextItems = Annotated[list[ShortText], Field(max_length=100)]


class RequirementContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)
    ]
    actor: str | None = Field(default=None, max_length=300)
    trigger: str | None = Field(default=None, max_length=2000)
    preconditions: TextItems = Field(default_factory=list)
    main_flow: TextItems = Field(default_factory=list)
    alternate_flows: TextItems = Field(default_factory=list)
    business_rules: TextItems = Field(default_factory=list)
    validation_rules: TextItems = Field(default_factory=list)
    inputs: TextItems = Field(default_factory=list)
    outputs: TextItems = Field(default_factory=list)
    error_conditions: TextItems = Field(default_factory=list)
    acceptance_criteria: TextItems = Field(default_factory=list)
    related_module: str | None = Field(default=None, max_length=200)
    related_api_endpoint: str | None = Field(default=None, max_length=500)
    priority: Priority = Priority.UNSPECIFIED
    requirement_type: Literal["FUNCTIONAL", "VALIDATION", "INTEGRATION", "DATA"] = "FUNCTIONAL"
    confidence_score: float | None = Field(default=None, ge=0, le=1)
    uncertainty_notes: TextItems = Field(default_factory=list)


class CandidateRequirement(RequirementContent):
    evidence_chunk_ids: list[UUID] = Field(min_length=1, max_length=64)


class GeneratedRequirements(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requirements: list[CandidateRequirement] = Field(min_length=1, max_length=50)


class RequirementCreate(RequirementContent):
    evidence_chunk_ids: list[UUID] = Field(default_factory=list, max_length=64)
    generation_method: Literal["MANUAL", "ARTIFACT"] = "MANUAL"


class RequirementUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    content: RequirementContent
    comments: str = Field(default="", max_length=4000)


class VersionReference(BaseModel):
    id: UUID
    expected_version: int = Field(ge=1)


class RequirementReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    action: ReviewAction
    comments: str = Field(default="", max_length=4000)
    duplicate_of_id: UUID | None = None
    merge_sources: list[VersionReference] = Field(default_factory=list, max_length=20)
    merged_content: RequirementContent | None = None

    @model_validator(mode="after")
    def validate_action_fields(self) -> Self:
        if self.action == ReviewAction.DUPLICATE and self.duplicate_of_id is None:
            raise ValueError("A duplicate decision requires the original requirement ID.")
        if self.action == ReviewAction.MERGE and (
            not self.merge_sources or self.merged_content is None
        ):
            raise ValueError("A merge requires versioned sources and explicitly reviewed content.")
        return self


class RequirementRead(RequirementContent):
    id: UUID
    project_id: UUID
    status: RequirementStatus
    version: int
    generation_method: GenerationMethod
    model_identifier: str | None
    model_version: str | None
    prompt_version: str | None
    generation_run_id: UUID | None
    generated_at: AwareDatetime | None
    reviewer_comments: str
    reviewed_by: UUID | None
    reviewed_at: AwareDatetime | None
    evidence_chunk_ids: list[UUID]
    created_at: AwareDatetime
    updated_at: AwareDatetime


class RequirementQuery(PaginationParameters):
    status: RequirementStatus | None = None
    priority: Priority | None = None
    source: GenerationMethod | None = None
    module: str | None = Field(default=None, max_length=200)
    search: str | None = Field(default=None, max_length=200)
    sort_by: Literal["created_at", "updated_at", "title"] = "created_at"
    sort_order: Literal["asc", "desc"] = "desc"


class RequirementHistoryQuery(PaginationParameters):
    sort_order: Literal["asc", "desc"] = "desc"


class GenerateRequirementsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunk_ids: list[UUID] = Field(min_length=1, max_length=64)


class RegenerateRequirementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    chunk_ids: list[UUID] = Field(default_factory=list, max_length=64)
    comments: str = Field(default="", max_length=4000)

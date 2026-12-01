from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.analyzers.base import Component
from app.core.source_types import JobStatus, RedactionStatus
from app.schemas.common import PaginationParameters


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_ids: list[UUID] = Field(min_length=1, max_length=100)


class AnalysisRead(BaseModel):
    id: UUID
    project_id: UUID
    job_id: UUID
    status: JobStatus
    source_ids: list[UUID]
    files_processed: int
    chunks_created: int
    components_detected: int
    limitations: list[dict[str, object]]
    created_at: AwareDatetime


class AnalysisQuery(PaginationParameters):
    status: JobStatus | None = None
    sort_order: Literal["asc", "desc"] = "desc"


class ChunkQuery(PaginationParameters):
    analysis_run_id: UUID | None = None
    file_id: UUID | None = None
    language: str | None = Field(default=None, max_length=32)
    component_type: str | None = Field(default=None, max_length=50)
    sort_order: Literal["asc", "desc"] = "asc"


class EvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    source_id: UUID
    file_id: UUID
    analysis_run_id: UUID
    relative_path: str
    language: str
    start_line: int
    end_line: int
    chunk_number: int
    content_hash: str
    parent_module: str
    component_type: str
    related_symbol: str | None
    related_endpoint: str | None
    token_estimate: int
    redaction_status: RedactionStatus
    created_at: AwareDatetime
    snippet: str = Field(max_length=1200)
    snippet_truncated: bool


class FileAnalysisRead(BaseModel):
    file_id: UUID
    relative_path: str
    components: list[Component]
    limitations: list[str]

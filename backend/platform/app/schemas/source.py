from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.core.source_types import (
    InventoryKind,
    JobStatus,
    RedactionStatus,
    SourceKind,
    SourceStatus,
)
from app.schemas.common import PaginationParameters


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    kind: SourceKind
    status: SourceStatus
    job_id: UUID | None = None
    repository_url: str | None
    reference: str | None
    resolved_commit: str | None
    received_bytes: int
    received_file_count: int
    accepted_file_count: int
    rejected_file_count: int
    duplicate_file_count: int
    expires_at: AwareDatetime
    completed_at: AwareDatetime | None
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_type: str
    project_id: UUID
    source_id: UUID | None
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    stage: str
    message: str
    error_code: str | None
    cancel_requested: bool
    created_at: AwareDatetime
    started_at: AwareDatetime | None
    completed_at: AwareDatetime | None
    version: int


class UploadReceipt(BaseModel):
    source: SourceRead
    job: JobRead | None = None
    duplicate: bool = False


class FileIssue(BaseModel):
    relative_path: str | None = None
    code: str
    message: str
    severity: Literal["REJECTED", "WARNING", "INFO"] = "REJECTED"


class SourceFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_id: UUID
    project_id: UUID
    relative_path: str
    extension: str
    language: str
    mime_type: str
    size_bytes: int
    content_hash: str
    sanitized_hash: str
    line_count: int
    redaction_status: RedactionStatus
    redaction_count: int
    duplicate_of_file_id: UUID | None
    category: str
    framework_indicators: list[str]
    created_at: AwareDatetime


class InventoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_id: UUID
    file_id: UUID | None
    kind: InventoryKind
    relative_path: str
    language: str | None
    category: str
    framework_indicators: list[str]
    uncertainty: str | None
    created_at: AwareDatetime


class ChunkUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: UUID | None = None
    relative_path: str = Field(min_length=1, max_length=1000)
    chunk_index: int = Field(ge=0)
    total_chunks: int = Field(ge=1, le=10000)
    content_base64: str = Field(max_length=28 * 1024 * 1024)
    expected_file_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_chunk_number(self) -> Self:
        if self.chunk_index >= self.total_chunks:
            raise ValueError("chunk_index must be less than total_chunks.")
        return self


class CompleteUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_file_count: int | None = Field(default=None, ge=1, le=100000)
    expected_total_bytes: int | None = Field(default=None, ge=0)


class UploadPartRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    relative_path: str
    chunk_index: int
    total_chunks: int
    size_bytes: int
    content_hash: str
    expected_file_hash: str | None


class SourceQuery(PaginationParameters):
    kind: SourceKind | None = None
    status: SourceStatus | None = None
    sort_by: Literal["created_at", "updated_at"] = "created_at"
    sort_order: Literal["asc", "desc"] = "desc"


class InventoryQuery(PaginationParameters):
    source_id: UUID | None = None
    kind: InventoryKind | None = None
    language: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=50)
    search: str | None = Field(default=None, max_length=200)
    sort_by: Literal["relative_path", "created_at"] = "relative_path"
    sort_order: Literal["asc", "desc"] = "asc"


class FileQuery(PaginationParameters):
    language: str | None = Field(default=None, max_length=32)
    search: str | None = Field(default=None, max_length=200)
    sort_order: Literal["asc", "desc"] = "asc"


class ReportQuery(PaginationParameters):
    severity: Literal["REJECTED", "WARNING", "INFO"] | None = None
    sort_order: Literal["asc", "desc"] = "asc"


class PartQuery(PaginationParameters):
    relative_path: str | None = Field(default=None, max_length=1000)
    sort_order: Literal["asc", "desc"] = "asc"

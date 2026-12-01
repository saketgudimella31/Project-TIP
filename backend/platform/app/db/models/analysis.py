from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdentifierMixin, TimestampMixin


class AnalysisRun(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (Index("ix_analysis_runs_project_created", "project_id", "created_at"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    source_ids: Mapped[list[str]] = mapped_column(JSON)
    files_processed: Mapped[int] = mapped_column(Integer, default=0)
    chunks_created: Mapped[int] = mapped_column(Integer, default=0)
    components_detected: Mapped[int] = mapped_column(Integer, default=0)
    limitations: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    file_results: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class SourceChunk(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "source_chunks"
    __table_args__ = (
        UniqueConstraint("analysis_run_id", "file_id", "chunk_number"),
        Index("ix_source_chunks_project_file", "project_id", "file_id"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    source_id: Mapped[UUID] = mapped_column(ForeignKey("source_connections.id"))
    file_id: Mapped[UUID] = mapped_column(ForeignKey("source_files.id"))
    analysis_run_id: Mapped[UUID] = mapped_column(ForeignKey("analysis_runs.id"))
    relative_path: Mapped[str] = mapped_column(Unicode(1000))
    language: Mapped[str] = mapped_column(Unicode(32))
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    chunk_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(UnicodeText)
    content_hash: Mapped[str] = mapped_column(String(64))
    parent_module: Mapped[str] = mapped_column(Unicode(1000))
    component_type: Mapped[str] = mapped_column(Unicode(50))
    related_symbol: Mapped[str | None] = mapped_column(Unicode(300))
    related_endpoint: Mapped[str | None] = mapped_column(Unicode(500))
    token_estimate: Mapped[int] = mapped_column(Integer)
    redaction_status: Mapped[str] = mapped_column(Unicode(32))
    limitations: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class AIGenerationRun(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "ai_generation_runs"
    __table_args__ = (Index("ix_ai_generation_runs_project_created", "project_id", "created_at"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    chunk_ids: Mapped[list[str]] = mapped_column(JSON)
    model_identifier: Mapped[str] = mapped_column(Unicode(255))
    model_version: Mapped[str] = mapped_column(Unicode(255))
    prompt_version: Mapped[str] = mapped_column(Unicode(100))
    generation_method: Mapped[str] = mapped_column(Unicode(16))
    requirements_created: Mapped[int] = mapped_column(Integer, default=0)
    validation_failures: Mapped[int] = mapped_column(Integer, default=0)
    regenerated_requirement_id: Mapped[UUID | None] = mapped_column(nullable=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))

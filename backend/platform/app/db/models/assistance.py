from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class GapSuggestion(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "gap_suggestions"
    __table_args__ = (
        Index("ix_gap_suggestions_project_requirement", "project_id", "requirement_id"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"))
    requirement_version: Mapped[int] = mapped_column(Integer)
    mapped_test_versions: Mapped[dict[str, int]] = mapped_column(JSON)
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    review_status: Mapped[str] = mapped_column(Unicode(16), default="SUGGESTED")
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str] = mapped_column(Unicode(4000), default="")
    model_identifier: Mapped[str] = mapped_column(Unicode(255))
    model_version: Mapped[str] = mapped_column(Unicode(255))
    prompt_version: Mapped[str] = mapped_column(Unicode(100))
    generation_mode: Mapped[str] = mapped_column(Unicode(16))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class TrainingDatasetRecord(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "training_dataset_records"
    __table_args__ = (
        UniqueConstraint("deduplication_key"),
        Index("ix_training_dataset_records_project_dataset", "project_id", "dataset_version"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    source_kind: Mapped[str] = mapped_column(Unicode(32))
    source_id: Mapped[UUID] = mapped_column()
    source_version: Mapped[int] = mapped_column(Integer)
    input_evidence: Mapped[dict[str, Any]] = mapped_column(JSON)
    original_output: Mapped[dict[str, Any]] = mapped_column(JSON)
    corrected_output: Mapped[dict[str, Any]] = mapped_column(JSON)
    dataset_version: Mapped[str] = mapped_column(Unicode(100))
    reviewer_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    data_quality_status: Mapped[str] = mapped_column(Unicode(16), default="PENDING")
    redaction_status: Mapped[str] = mapped_column(Unicode(32), default="REVIEW_REQUIRED")
    export_status: Mapped[str] = mapped_column(Unicode(16), default="NOT_EXPORTED")
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str] = mapped_column(Unicode(4000), default="")
    deduplication_key: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}

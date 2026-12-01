from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.source_types import JobStatus
from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class BackgroundJob(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        UniqueConstraint("deduplication_key"),
        Index("ix_background_jobs_status_created", "status", "created_at"),
        Index("ix_background_jobs_project_id", "project_id"),
        Index("ix_background_jobs_source_id", "source_id"),
        CheckConstraint("progress >= 0 AND progress <= 100", name="progress_bounds"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), nullable=False)
    source_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("source_connections.id"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(Unicode(64), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(
        JSON, default=dict, server_default="{}", nullable=False
    )
    deduplication_key: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[JobStatus] = mapped_column(
        Enum(JobStatus, native_enum=False, create_constraint=True, name="job_status", length=32),
        default=JobStatus.QUEUED,
        nullable=False,
    )
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stage: Mapped[str] = mapped_column(Unicode(64), default="QUEUED", nullable=False)
    message: Mapped[str] = mapped_column(
        Unicode(256), default="Waiting for ingestion.", nullable=False
    )
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    request_id: Mapped[UUID] = mapped_column(nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version}

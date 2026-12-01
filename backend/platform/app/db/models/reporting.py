from typing import Any
from uuid import UUID

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Unicode, UnicodeText
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdentifierMixin, TimestampMixin


class CoverageRun(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "coverage_runs"
    __table_args__ = (Index("ix_coverage_runs_project_created", "project_id", "created_at"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    filters: Mapped[dict[str, Any]] = mapped_column(JSON)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    coverage_version: Mapped[str] = mapped_column(Unicode(64))
    calculation_status: Mapped[str] = mapped_column(Unicode(32), default="QUEUED")
    approved_requirement_count: Mapped[int] = mapped_column(Integer, default=0)
    covered_requirement_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class ExportRecord(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "exports"
    __table_args__ = (Index("ix_exports_project_created", "project_id", "created_at"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    format: Mapped[str] = mapped_column(Unicode(16))
    resource: Mapped[str] = mapped_column(Unicode(32))
    filters: Mapped[dict[str, Any]] = mapped_column(JSON)
    export_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    content: Mapped[str | None] = mapped_column(UnicodeText)
    content_hash: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))

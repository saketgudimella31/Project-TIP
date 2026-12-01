from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utc_now
from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class JiraItem(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "jira_items"
    __table_args__ = (
        UniqueConstraint("project_id", "issue_key"),
        Index("ix_jira_items_project_type", "project_id", "issue_type"),
        Index("ix_jira_items_parent", "project_id", "parent_key"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    issue_key: Mapped[str] = mapped_column(Unicode(100))
    jira_project_key: Mapped[str] = mapped_column(Unicode(50))
    issue_type: Mapped[str] = mapped_column(Unicode(32))
    summary: Mapped[str] = mapped_column(Unicode(1000))
    parent_key: Mapped[str | None] = mapped_column(Unicode(100))
    data: Mapped[dict[str, Any]] = mapped_column(JSON)
    last_synced_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}


class JiraSyncRun(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "jira_sync_runs"
    __table_args__ = (Index("ix_jira_sync_runs_project_created", "project_id", "created_at"),)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    jira_project_key: Mapped[str] = mapped_column(Unicode(50))
    mode: Mapped[str] = mapped_column(Unicode(16))
    items_synced: Mapped[int] = mapped_column(Integer, default=0)
    rejected_items: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(Unicode(100))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class RequirementMatch(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "requirement_matches"
    __table_args__ = (
        UniqueConstraint("deduplication_key"),
        Index("ix_requirement_matches_project_source", "project_id", "source_requirement_id"),
        CheckConstraint("similarity_score >= 0 AND similarity_score <= 1", name="score_bounds"),
        CheckConstraint(
            "(candidate_requirement_id IS NOT NULL AND jira_item_id IS NULL) OR "
            "(candidate_requirement_id IS NULL AND jira_item_id IS NOT NULL)",
            name="candidate_target",
        ),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    source_requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"))
    candidate_requirement_id: Mapped[UUID | None] = mapped_column(ForeignKey("requirements.id"))
    jira_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("jira_items.id"))
    comparison_source: Mapped[str] = mapped_column(Unicode(32))
    match_method: Mapped[str] = mapped_column(Unicode(64))
    similarity_score: Mapped[float] = mapped_column(Float)
    explanation: Mapped[str] = mapped_column(Unicode(2000))
    suggested_decision: Mapped[str] = mapped_column(Unicode(64))
    review_status: Mapped[str] = mapped_column(Unicode(32), default="PENDING_REVIEW")
    reviewer_decision: Mapped[str | None] = mapped_column(Unicode(32))
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str] = mapped_column(Unicode(4000), default="")
    source_version: Mapped[int] = mapped_column(Integer)
    candidate_version: Mapped[int] = mapped_column(Integer)
    model_identifier: Mapped[str] = mapped_column(Unicode(255))
    model_version: Mapped[str] = mapped_column(Unicode(255))
    deduplication_key: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}

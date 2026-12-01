from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.quality_types import MappingStatus
from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class TraceabilityLink(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "traceability_links"
    __table_args__ = (
        UniqueConstraint("requirement_id", "test_case_id"),
        Index("ix_traceability_links_project_status", "project_id", "approval_status"),
        CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0 AND similarity_score <= 1)",
            name="similarity_bounds",
        ),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"))
    test_case_id: Mapped[UUID] = mapped_column(ForeignKey("test_cases.id"))
    mapping_method: Mapped[str] = mapped_column(Unicode(64))
    similarity_score: Mapped[float | None] = mapped_column(Float)
    mapping_evidence: Mapped[dict[str, Any]] = mapped_column(JSON)
    ai_suggested: Mapped[bool] = mapped_column(Boolean)
    approval_status: Mapped[MappingStatus] = mapped_column(
        Enum(
            MappingStatus,
            native_enum=False,
            create_constraint=True,
            name="mapping_status",
            length=16,
        )
    )
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    notes: Mapped[str] = mapped_column(Unicode(4000), default="")
    requirement_version: Mapped[int] = mapped_column(Integer)
    test_case_version: Mapped[int] = mapped_column(Integer)
    model_identifier: Mapped[str | None] = mapped_column(Unicode(255))
    model_version: Mapped[str | None] = mapped_column(Unicode(255))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}

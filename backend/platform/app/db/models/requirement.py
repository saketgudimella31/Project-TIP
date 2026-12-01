from datetime import datetime
from typing import Any, NoReturn
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Unicode,
    UniqueConstraint,
    event,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from app.core.requirement_types import GenerationMethod, Priority, RequirementStatus
from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class Requirement(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "requirements"
    __table_args__ = (
        Index("ix_requirements_project_status", "project_id", "status"),
        Index("ix_requirements_project_priority", "project_id", "priority"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(Unicode(300))
    module: Mapped[str | None] = mapped_column(Unicode(200))
    priority: Mapped[Priority] = mapped_column(
        Enum(
            Priority,
            native_enum=False,
            create_constraint=True,
            name="requirement_priority",
            length=16,
        )
    )
    content: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[RequirementStatus] = mapped_column(
        Enum(
            RequirementStatus,
            native_enum=False,
            create_constraint=True,
            name="requirement_status",
            length=32,
        ),
        default=RequirementStatus.PENDING_REVIEW,
    )
    generation_method: Mapped[GenerationMethod] = mapped_column(
        Enum(
            GenerationMethod,
            native_enum=False,
            create_constraint=True,
            name="requirement_generation_method",
            length=16,
        )
    )
    generation_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("ai_generation_runs.id"))
    model_identifier: Mapped[str | None] = mapped_column(Unicode(255))
    model_version: Mapped[str | None] = mapped_column(Unicode(255))
    prompt_version: Mapped[str | None] = mapped_column(Unicode(100))
    generated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    reviewer_comments: Mapped[str] = mapped_column(Unicode(4000), default="")
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    duplicate_of_id: Mapped[UUID | None] = mapped_column(ForeignKey("requirements.id"))
    merged_into_id: Mapped[UUID | None] = mapped_column(ForeignKey("requirements.id"))
    original_output: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class RequirementVersion(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "requirement_versions"
    __table_args__ = (UniqueConstraint("requirement_id", "version"),)
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"))
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)
    changed_fields: Mapped[list[str]] = mapped_column(JSON)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class RequirementEvidence(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "requirement_evidence"
    __table_args__ = (UniqueConstraint("requirement_id", "version", "chunk_id"),)
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"))
    version: Mapped[int] = mapped_column(Integer)
    chunk_id: Mapped[UUID] = mapped_column(ForeignKey("source_chunks.id"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class RequirementReview(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "requirement_reviews"
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("requirements.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(Unicode(32))
    previous_status: Mapped[str] = mapped_column(Unicode(32))
    new_status: Mapped[str] = mapped_column(Unicode(32))
    comments: Mapped[str] = mapped_column(Unicode(4000))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


@event.listens_for(RequirementVersion, "before_update")
@event.listens_for(RequirementVersion, "before_delete")
@event.listens_for(RequirementEvidence, "before_update")
@event.listens_for(RequirementEvidence, "before_delete")
@event.listens_for(RequirementReview, "before_update")
@event.listens_for(RequirementReview, "before_delete")
def reject_history_mutation(
    mapper: Mapper[Any], connection: Connection, target: object
) -> NoReturn:
    raise ValueError("Requirement evidence, versions, and reviews are append-only.")

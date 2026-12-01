from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.quality_types import AutomationStatus, TestCaseStatus
from app.core.requirement_types import Priority
from app.db.base import Base, IdentifierMixin, TimestampMixin


class TestCase(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("reference_key"),
        Index("ix_test_cases_project_status", "project_id", "status"),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str] = mapped_column(Unicode(300))
    objective: Mapped[str] = mapped_column(Unicode(10000))
    preconditions: Mapped[list[str]] = mapped_column(JSON, default=list)
    test_type: Mapped[str] = mapped_column(Unicode(50))
    priority: Mapped[Priority] = mapped_column(
        Enum(
            Priority,
            native_enum=False,
            create_constraint=True,
            name="test_case_priority",
            length=16,
        )
    )
    automation_status: Mapped[AutomationStatus] = mapped_column(
        Enum(
            AutomationStatus,
            native_enum=False,
            create_constraint=True,
            name="automation_status",
            length=16,
        )
    )
    source_system: Mapped[str] = mapped_column(Unicode(32))
    external_id: Mapped[str | None] = mapped_column(Unicode(200))
    source_reference: Mapped[str | None] = mapped_column(Unicode(1000))
    jira_reference: Mapped[str | None] = mapped_column(Unicode(200))
    requirement_references: Mapped[list[str]] = mapped_column(JSON, default=list)
    module: Mapped[str | None] = mapped_column(Unicode(200))
    status: Mapped[TestCaseStatus] = mapped_column(
        Enum(
            TestCaseStatus,
            native_enum=False,
            create_constraint=True,
            name="test_case_status",
            length=16,
        )
    )
    reference_key: Mapped[str] = mapped_column(String(64))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class TestCaseStep(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "test_case_steps"
    __table_args__ = (UniqueConstraint("test_case_id", "step_number"),)
    test_case_id: Mapped[UUID] = mapped_column(ForeignKey("test_cases.id"))
    step_number: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(Unicode(4000))
    expected_result: Mapped[str] = mapped_column(Unicode(4000))


class TestCaseImportRun(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "test_case_import_runs"
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[UUID] = mapped_column(ForeignKey("background_jobs.id"), unique=True)
    created: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    issues: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))

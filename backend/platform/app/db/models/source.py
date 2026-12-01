from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.source_types import InventoryKind, RedactionStatus, SourceKind, SourceStatus
from app.db.base import Base, IdentifierMixin, TimestampMixin, UTCDateTime


class SourceConnection(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "source_connections"
    __table_args__ = (
        Index("ix_source_connections_project_created", "project_id", "created_at"),
        Index("ix_source_connections_status_expiry", "status", "expires_at"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), nullable=False)
    kind: Mapped[SourceKind] = mapped_column(
        Enum(SourceKind, native_enum=False, create_constraint=True, name="source_kind", length=16),
        nullable=False,
    )
    status: Mapped[SourceStatus] = mapped_column(
        Enum(
            SourceStatus, native_enum=False, create_constraint=True, name="source_status", length=32
        ),
        default=SourceStatus.UPLOADING,
        nullable=False,
    )
    repository_url: Mapped[str | None] = mapped_column(Unicode(1000), nullable=True)
    reference: Mapped[str | None] = mapped_column(Unicode(255), nullable=True)
    resolved_commit: Mapped[str | None] = mapped_column(String(64), nullable=True)
    selected_paths: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    include_all: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    manifest: Mapped[list[dict[str, str | int | None]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    issues: Mapped[list[dict[str, str | None]]] = mapped_column(JSON, default=list, nullable=False)
    fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    received_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    received_file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    accepted_file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rejected_file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class SourceFile(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "source_files"
    __table_args__ = (
        UniqueConstraint("source_id", "path_key"),
        Index("ix_source_files_project_hash", "project_id", "content_hash"),
        Index("ix_source_files_project_language", "project_id", "language"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), nullable=False)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("source_connections.id"), nullable=False)
    relative_path: Mapped[str] = mapped_column(Unicode(1000), nullable=False)
    path_key: Mapped[str] = mapped_column(String(64), nullable=False)
    extension: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    language: Mapped[str] = mapped_column(Unicode(32), nullable=False)
    mime_type: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    sanitized_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[str] = mapped_column(UnicodeText, nullable=False)
    line_count: Mapped[int] = mapped_column(Integer, nullable=False)
    redaction_status: Mapped[RedactionStatus] = mapped_column(
        Enum(
            RedactionStatus,
            native_enum=False,
            create_constraint=True,
            name="redaction_status",
            length=16,
        ),
        nullable=False,
    )
    redaction_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_of_file_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("source_files.id"), nullable=True
    )
    category: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    framework_indicators: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version}


class SourceInventoryItem(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "source_inventory_items"
    __table_args__ = (
        UniqueConstraint("source_id", "kind", "path_key"),
        Index("ix_source_inventory_items_project_kind", "project_id", "kind"),
        Index("ix_source_inventory_items_file_id", "file_id"),
    )

    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), nullable=False)
    source_id: Mapped[UUID] = mapped_column(ForeignKey("source_connections.id"), nullable=False)
    file_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_files.id"), nullable=True)
    kind: Mapped[InventoryKind] = mapped_column(
        Enum(
            InventoryKind,
            native_enum=False,
            create_constraint=True,
            name="inventory_kind",
            length=16,
        ),
        nullable=False,
    )
    relative_path: Mapped[str] = mapped_column(Unicode(1000), nullable=False)
    path_key: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str | None] = mapped_column(Unicode(32), nullable=True)
    category: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    framework_indicators: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    uncertainty: Mapped[str | None] = mapped_column(Unicode(255), nullable=True)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)


class UploadPart(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "upload_parts"
    __table_args__ = (UniqueConstraint("source_id", "path_key", "chunk_index"),)

    source_id: Mapped[UUID] = mapped_column(ForeignKey("source_connections.id"), nullable=False)
    relative_path: Mapped[str] = mapped_column(Unicode(1000), nullable=False)
    path_key: Mapped[str] = mapped_column(String(64), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    total_chunks: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    staged_id: Mapped[UUID] = mapped_column(nullable=False)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), nullable=False)

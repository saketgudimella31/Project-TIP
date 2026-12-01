"""Persist source ingestion, upload parts, inventory, and ingestion jobs."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mssql

from alembic import op

revision: str = "0003_sources"
down_revision: str | Sequence[str] | None = "0002_projects"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column[object]]:
    timestamp = sa.DateTime(timezone=True).with_variant(mssql.DATETIMEOFFSET(), "mssql")
    return [
        sa.Column("created_at", timestamp, nullable=False),
        sa.Column("updated_at", timestamp, nullable=False),
    ]


def upgrade() -> None:
    timestamp = sa.DateTime(timezone=True).with_variant(mssql.DATETIMEOFFSET(), "mssql")
    op.create_table(
        "source_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "FILES",
                "CHUNKS",
                "ZIP",
                "GITHUB",
                "GITLAB",
                native_enum=False,
                create_constraint=True,
                name="source_kind",
                length=16,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "UPLOADING",
                "QUEUED",
                "PROCESSING",
                "COMPLETED",
                "PARTIALLY_COMPLETED",
                "FAILED",
                "CANCELLED",
                native_enum=False,
                create_constraint=True,
                name="source_status",
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("repository_url", sa.Unicode(1000), nullable=True),
        sa.Column("reference", sa.Unicode(255), nullable=True),
        sa.Column("resolved_commit", sa.String(64), nullable=True),
        sa.Column("selected_paths", sa.JSON(), nullable=False),
        sa.Column("include_all", sa.Boolean(), nullable=False),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=True),
        sa.Column("received_bytes", sa.BigInteger(), nullable=False),
        sa.Column("received_file_count", sa.Integer(), nullable=False),
        sa.Column("accepted_file_count", sa.Integer(), nullable=False),
        sa.Column("rejected_file_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_file_count", sa.Integer(), nullable=False),
        sa.Column("expires_at", timestamp, nullable=False),
        sa.Column("completed_at", timestamp, nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_index(
        "ix_source_connections_project_created", "source_connections", ["project_id", "created_at"]
    )
    op.create_index(
        "ix_source_connections_status_expiry", "source_connections", ["status", "expires_at"]
    )
    op.create_table(
        "source_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("source_connections.id"), nullable=False),
        sa.Column("relative_path", sa.Unicode(1000), nullable=False),
        sa.Column("path_key", sa.String(64), nullable=False),
        sa.Column("extension", sa.Unicode(32), nullable=False),
        sa.Column("language", sa.Unicode(32), nullable=False),
        sa.Column("mime_type", sa.Unicode(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("sanitized_hash", sa.String(64), nullable=False),
        sa.Column("content", sa.UnicodeText(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.Column(
            "redaction_status",
            sa.Enum(
                "NOT_DETECTED",
                "REDACTED",
                native_enum=False,
                create_constraint=True,
                name="redaction_status",
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("redaction_count", sa.Integer(), nullable=False),
        sa.Column(
            "duplicate_of_file_id", sa.Uuid(), sa.ForeignKey("source_files.id"), nullable=True
        ),
        sa.Column("category", sa.Unicode(50), nullable=False),
        sa.Column("framework_indicators", sa.JSON(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("source_id", "path_key"),
    )
    op.create_index("ix_source_files_project_hash", "source_files", ["project_id", "content_hash"])
    op.create_index("ix_source_files_project_language", "source_files", ["project_id", "language"])
    op.create_table(
        "source_inventory_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("source_connections.id"), nullable=False),
        sa.Column("file_id", sa.Uuid(), sa.ForeignKey("source_files.id"), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "FILE",
                "DIRECTORY",
                native_enum=False,
                create_constraint=True,
                name="inventory_kind",
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("relative_path", sa.Unicode(1000), nullable=False),
        sa.Column("path_key", sa.String(64), nullable=False),
        sa.Column("language", sa.Unicode(32), nullable=True),
        sa.Column("category", sa.Unicode(50), nullable=False),
        sa.Column("framework_indicators", sa.JSON(), nullable=False),
        sa.Column("uncertainty", sa.Unicode(255), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("source_id", "kind", "path_key"),
    )
    op.create_index(
        "ix_source_inventory_items_project_kind", "source_inventory_items", ["project_id", "kind"]
    )
    op.create_index("ix_source_inventory_items_file_id", "source_inventory_items", ["file_id"])
    op.create_table(
        "upload_parts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("source_connections.id"), nullable=False),
        sa.Column("relative_path", sa.Unicode(1000), nullable=False),
        sa.Column("path_key", sa.String(64), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("total_chunks", sa.Integer(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("expected_file_hash", sa.String(64), nullable=True),
        sa.Column("staged_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("source_id", "path_key", "chunk_index"),
    )
    op.create_table(
        "background_jobs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("project_id", sa.Uuid(), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("source_id", sa.Uuid(), sa.ForeignKey("source_connections.id"), nullable=True),
        sa.Column("job_type", sa.Unicode(64), nullable=False),
        sa.Column("deduplication_key", sa.String(64), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "QUEUED",
                "RUNNING",
                "SUCCEEDED",
                "FAILED",
                "PARTIALLY_SUCCEEDED",
                "CANCELLED",
                native_enum=False,
                create_constraint=True,
                name="job_status",
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("stage", sa.Unicode(64), nullable=False),
        sa.Column("message", sa.Unicode(256), nullable=False),
        sa.Column("error_code", sa.String(100), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", timestamp, nullable=True),
        sa.Column("completed_at", timestamp, nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("deduplication_key"),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name="progress_bounds"),
    )
    op.create_index(
        "ix_background_jobs_status_created", "background_jobs", ["status", "created_at"]
    )
    op.create_index("ix_background_jobs_project_id", "background_jobs", ["project_id"])
    op.create_index("ix_background_jobs_source_id", "background_jobs", ["source_id"])


def downgrade() -> None:
    op.drop_table("background_jobs")
    op.drop_table("upload_parts")
    op.drop_table("source_inventory_items")
    op.drop_table("source_files")
    op.drop_table("source_connections")

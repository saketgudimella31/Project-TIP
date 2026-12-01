"""analysis and reviewed requirements"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_requirements"
down_revision: str | Sequence[str] | None = "0003_sources"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_generation_runs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_ids", sa.JSON(), nullable=False),
        sa.Column("model_identifier", sa.Unicode(length=255), nullable=False),
        sa.Column("model_version", sa.Unicode(length=255), nullable=False),
        sa.Column("prompt_version", sa.Unicode(length=100), nullable=False),
        sa.Column("generation_method", sa.Unicode(length=16), nullable=False),
        sa.Column("requirements_created", sa.Integer(), nullable=False),
        sa.Column("validation_failures", sa.Integer(), nullable=False),
        sa.Column("regenerated_requirement_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_ai_generation_runs_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["background_jobs.id"],
            name=op.f("fk_ai_generation_runs_job_id_background_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_ai_generation_runs_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_generation_runs")),
        sa.UniqueConstraint("job_id", name=op.f("uq_ai_generation_runs_job_id")),
    )
    op.create_index(
        "ix_ai_generation_runs_project_created",
        "ai_generation_runs",
        ["project_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "analysis_runs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("source_ids", sa.JSON(), nullable=False),
        sa.Column("files_processed", sa.Integer(), nullable=False),
        sa.Column("chunks_created", sa.Integer(), nullable=False),
        sa.Column("components_detected", sa.Integer(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("file_results", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_analysis_runs_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["background_jobs.id"], name=op.f("fk_analysis_runs_job_id_background_jobs")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_analysis_runs_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analysis_runs")),
        sa.UniqueConstraint("job_id", name=op.f("uq_analysis_runs_job_id")),
    )
    op.create_index(
        "ix_analysis_runs_project_created",
        "analysis_runs",
        ["project_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "requirements",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Unicode(length=300), nullable=False),
        sa.Column("module", sa.Unicode(length=200), nullable=True),
        sa.Column(
            "priority",
            sa.Enum(
                "CRITICAL",
                "HIGH",
                "MEDIUM",
                "LOW",
                "UNSPECIFIED",
                name="requirement_priority",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "GENERATED",
                "PENDING_REVIEW",
                "APPROVED",
                "REJECTED",
                "EDITED",
                "MERGED",
                "DUPLICATE",
                "REQUIRES_REGENERATION",
                name="requirement_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "generation_method",
            sa.Enum(
                "AI",
                "MOCK",
                "MANUAL",
                "ARTIFACT",
                name="requirement_generation_method",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("generation_run_id", sa.Uuid(), nullable=True),
        sa.Column("model_identifier", sa.Unicode(length=255), nullable=True),
        sa.Column("model_version", sa.Unicode(length=255), nullable=True),
        sa.Column("prompt_version", sa.Unicode(length=100), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_comments", sa.Unicode(length=4000), nullable=False),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duplicate_of_id", sa.Uuid(), nullable=True),
        sa.Column("merged_into_id", sa.Uuid(), nullable=True),
        sa.Column("original_output", sa.JSON(), nullable=True),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_requirements_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["duplicate_of_id"],
            ["requirements.id"],
            name=op.f("fk_requirements_duplicate_of_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["generation_run_id"],
            ["ai_generation_runs.id"],
            name=op.f("fk_requirements_generation_run_id_ai_generation_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["merged_into_id"],
            ["requirements.id"],
            name=op.f("fk_requirements_merged_into_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_requirements_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"], ["users.id"], name=op.f("fk_requirements_reviewed_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_requirements_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirements")),
    )
    op.create_index(
        "ix_requirements_project_priority", "requirements", ["project_id", "priority"], unique=False
    )
    op.create_index(
        "ix_requirements_project_status", "requirements", ["project_id", "status"], unique=False
    )
    op.create_table(
        "source_chunks",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("file_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_run_id", sa.Uuid(), nullable=False),
        sa.Column("relative_path", sa.Unicode(length=1000), nullable=False),
        sa.Column("language", sa.Unicode(length=32), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("chunk_number", sa.Integer(), nullable=False),
        sa.Column("content", sa.UnicodeText(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("parent_module", sa.Unicode(length=1000), nullable=False),
        sa.Column("component_type", sa.Unicode(length=50), nullable=False),
        sa.Column("related_symbol", sa.Unicode(length=300), nullable=True),
        sa.Column("related_endpoint", sa.Unicode(length=500), nullable=True),
        sa.Column("token_estimate", sa.Integer(), nullable=False),
        sa.Column("redaction_status", sa.Unicode(length=32), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["analysis_run_id"],
            ["analysis_runs.id"],
            name=op.f("fk_source_chunks_analysis_run_id_analysis_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_source_chunks_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["file_id"], ["source_files.id"], name=op.f("fk_source_chunks_file_id_source_files")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_source_chunks_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_connections.id"],
            name=op.f("fk_source_chunks_source_id_source_connections"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_chunks")),
        sa.UniqueConstraint(
            "analysis_run_id",
            "file_id",
            "chunk_number",
            name=op.f("uq_source_chunks_analysis_run_id"),
        ),
    )
    op.create_index(
        "ix_source_chunks_project_file", "source_chunks", ["project_id", "file_id"], unique=False
    )
    op.create_table(
        "requirement_evidence",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["source_chunks.id"],
            name=op.f("fk_requirement_evidence_chunk_id_source_chunks"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_requirement_evidence_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name=op.f("fk_requirement_evidence_requirement_id_requirements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement_evidence")),
        sa.UniqueConstraint(
            "requirement_id",
            "version",
            "chunk_id",
            name=op.f("uq_requirement_evidence_requirement_id"),
        ),
    )
    op.create_table(
        "requirement_reviews",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("action", sa.Unicode(length=32), nullable=False),
        sa.Column("previous_status", sa.Unicode(length=32), nullable=False),
        sa.Column("new_status", sa.Unicode(length=32), nullable=False),
        sa.Column("comments", sa.Unicode(length=4000), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_requirement_reviews_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name=op.f("fk_requirement_reviews_requirement_id_requirements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement_reviews")),
    )
    op.create_index(
        op.f("ix_requirement_reviews_requirement_id"),
        "requirement_reviews",
        ["requirement_id"],
        unique=False,
    )
    op.create_table(
        "requirement_versions",
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.Column("changed_fields", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_requirement_versions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name=op.f("fk_requirement_versions_requirement_id_requirements"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement_versions")),
        sa.UniqueConstraint(
            "requirement_id", "version", name=op.f("uq_requirement_versions_requirement_id")
        ),
    )
    op.add_column(
        "background_jobs", sa.Column("payload", sa.JSON(), server_default="{}", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("background_jobs", "payload", mssql_drop_default=True)
    op.drop_table("requirement_versions")
    op.drop_index(op.f("ix_requirement_reviews_requirement_id"), table_name="requirement_reviews")
    op.drop_table("requirement_reviews")
    op.drop_table("requirement_evidence")
    op.drop_index("ix_source_chunks_project_file", table_name="source_chunks")
    op.drop_table("source_chunks")
    op.drop_index("ix_requirements_project_status", table_name="requirements")
    op.drop_index("ix_requirements_project_priority", table_name="requirements")
    op.drop_table("requirements")
    op.drop_index("ix_analysis_runs_project_created", table_name="analysis_runs")
    op.drop_table("analysis_runs")
    op.drop_index("ix_ai_generation_runs_project_created", table_name="ai_generation_runs")
    op.drop_table("ai_generation_runs")

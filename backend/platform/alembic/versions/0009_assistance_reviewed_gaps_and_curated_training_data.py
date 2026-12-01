"""reviewed gaps and curated training data"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_assistance"
down_revision: str | Sequence[str] | None = "0008_reporting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "training_dataset_records",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source_kind", sa.Unicode(length=32), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("input_evidence", sa.JSON(), nullable=False),
        sa.Column("original_output", sa.JSON(), nullable=False),
        sa.Column("corrected_output", sa.JSON(), nullable=False),
        sa.Column("dataset_version", sa.Unicode(length=100), nullable=False),
        sa.Column("reviewer_approved", sa.Boolean(), nullable=False),
        sa.Column("data_quality_status", sa.Unicode(length=16), nullable=False),
        sa.Column("redaction_status", sa.Unicode(length=32), nullable=False),
        sa.Column("export_status", sa.Unicode(length=16), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Unicode(length=4000), nullable=False),
        sa.Column("deduplication_key", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_training_dataset_records_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_training_dataset_records_project_id_projects"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_training_dataset_records_reviewer_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_training_dataset_records_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_training_dataset_records")),
        sa.UniqueConstraint(
            "deduplication_key", name=op.f("uq_training_dataset_records_deduplication_key")
        ),
    )
    op.create_index(
        "ix_training_dataset_records_project_dataset",
        "training_dataset_records",
        ["project_id", "dataset_version"],
        unique=False,
    )
    op.create_table(
        "gap_suggestions",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_version", sa.Integer(), nullable=False),
        sa.Column("mapped_test_versions", sa.JSON(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.Unicode(length=16), nullable=False),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Unicode(length=4000), nullable=False),
        sa.Column("model_identifier", sa.Unicode(length=255), nullable=False),
        sa.Column("model_version", sa.Unicode(length=255), nullable=False),
        sa.Column("prompt_version", sa.Unicode(length=100), nullable=False),
        sa.Column("generation_mode", sa.Unicode(length=16), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_gap_suggestions_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["background_jobs.id"],
            name=op.f("fk_gap_suggestions_job_id_background_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_gap_suggestions_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name=op.f("fk_gap_suggestions_requirement_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"], ["users.id"], name=op.f("fk_gap_suggestions_reviewer_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_gap_suggestions_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_gap_suggestions")),
    )
    op.create_index(
        "ix_gap_suggestions_project_requirement",
        "gap_suggestions",
        ["project_id", "requirement_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_gap_suggestions_project_requirement", table_name="gap_suggestions")
    op.drop_table("gap_suggestions")
    op.drop_index(
        "ix_training_dataset_records_project_dataset", table_name="training_dataset_records"
    )
    op.drop_table("training_dataset_records")

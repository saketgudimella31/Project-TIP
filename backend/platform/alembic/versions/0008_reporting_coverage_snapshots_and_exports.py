"""coverage snapshots and exports"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_reporting"
down_revision: str | Sequence[str] | None = "0007_traceability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "coverage_runs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("coverage_version", sa.Unicode(length=64), nullable=False),
        sa.Column("calculation_status", sa.Unicode(length=32), nullable=False),
        sa.Column("approved_requirement_count", sa.Integer(), nullable=False),
        sa.Column("covered_requirement_count", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_coverage_runs_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["background_jobs.id"], name=op.f("fk_coverage_runs_job_id_background_jobs")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_coverage_runs_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_coverage_runs")),
        sa.UniqueConstraint("job_id", name=op.f("uq_coverage_runs_job_id")),
    )
    op.create_index(
        "ix_coverage_runs_project_created",
        "coverage_runs",
        ["project_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "exports",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("format", sa.Unicode(length=16), nullable=False),
        sa.Column("resource", sa.Unicode(length=32), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("export_metadata", sa.JSON(), nullable=False),
        sa.Column("content", sa.UnicodeText(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_exports_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["background_jobs.id"], name=op.f("fk_exports_job_id_background_jobs")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_exports_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_exports")),
        sa.UniqueConstraint("job_id", name=op.f("uq_exports_job_id")),
    )
    op.create_index(
        "ix_exports_project_created", "exports", ["project_id", "created_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_exports_project_created", table_name="exports")
    op.drop_table("exports")
    op.drop_index("ix_coverage_runs_project_created", table_name="coverage_runs")
    op.drop_table("coverage_runs")

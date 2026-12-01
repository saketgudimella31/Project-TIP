"""test cases and reviewed traceability"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_traceability"
down_revision: str | Sequence[str] | None = "0006_comparison"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "test_cases",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Unicode(length=300), nullable=False),
        sa.Column("objective", sa.Unicode(length=10000), nullable=False),
        sa.Column("preconditions", sa.JSON(), nullable=False),
        sa.Column("test_type", sa.Unicode(length=50), nullable=False),
        sa.Column(
            "priority",
            sa.Enum(
                "CRITICAL",
                "HIGH",
                "MEDIUM",
                "LOW",
                "UNSPECIFIED",
                name="test_case_priority",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column(
            "automation_status",
            sa.Enum(
                "MANUAL",
                "AUTOMATED",
                "PLANNED",
                name="automation_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("source_system", sa.Unicode(length=32), nullable=False),
        sa.Column("external_id", sa.Unicode(length=200), nullable=True),
        sa.Column("source_reference", sa.Unicode(length=1000), nullable=True),
        sa.Column("jira_reference", sa.Unicode(length=200), nullable=True),
        sa.Column("requirement_references", sa.JSON(), nullable=False),
        sa.Column("module", sa.Unicode(length=200), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "ACTIVE",
                "DRAFT",
                "RETIRED",
                name="test_case_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("reference_key", sa.String(length=64), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_test_cases_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_test_cases_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_test_cases_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_cases")),
        sa.UniqueConstraint("reference_key", name=op.f("uq_test_cases_reference_key")),
    )
    op.create_index(
        "ix_test_cases_project_status", "test_cases", ["project_id", "status"], unique=False
    )
    op.create_table(
        "test_case_steps",
        sa.Column("test_case_id", sa.Uuid(), nullable=False),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("action", sa.Unicode(length=4000), nullable=False),
        sa.Column("expected_result", sa.Unicode(length=4000), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["test_case_id"],
            ["test_cases.id"],
            name=op.f("fk_test_case_steps_test_case_id_test_cases"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_case_steps")),
        sa.UniqueConstraint(
            "test_case_id", "step_number", name=op.f("uq_test_case_steps_test_case_id")
        ),
    )
    op.create_table(
        "test_case_import_runs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("duplicates", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_test_case_import_runs_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["background_jobs.id"],
            name=op.f("fk_test_case_import_runs_job_id_background_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_test_case_import_runs_project_id_projects"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_test_case_import_runs")),
        sa.UniqueConstraint("job_id", name=op.f("uq_test_case_import_runs_job_id")),
    )
    op.create_index(
        op.f("ix_test_case_import_runs_project_id"),
        "test_case_import_runs",
        ["project_id"],
        unique=False,
    )
    op.create_table(
        "traceability_links",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_id", sa.Uuid(), nullable=False),
        sa.Column("mapping_method", sa.Unicode(length=64), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=True),
        sa.Column("mapping_evidence", sa.JSON(), nullable=False),
        sa.Column("ai_suggested", sa.Boolean(), nullable=False),
        sa.Column(
            "approval_status",
            sa.Enum(
                "SUGGESTED",
                "APPROVED",
                "REJECTED",
                "MANUAL",
                "STALE",
                name="mapping_status",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            nullable=False,
        ),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Unicode(length=4000), nullable=False),
        sa.Column("requirement_version", sa.Integer(), nullable=False),
        sa.Column("test_case_version", sa.Integer(), nullable=False),
        sa.Column("model_identifier", sa.Unicode(length=255), nullable=True),
        sa.Column("model_version", sa.Unicode(length=255), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0 AND similarity_score <= 1)",
            name=op.f("ck_traceability_links_similarity_bounds"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_traceability_links_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_traceability_links_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["requirements.id"],
            name=op.f("fk_traceability_links_requirement_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"], ["users.id"], name=op.f("fk_traceability_links_reviewer_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["test_case_id"],
            ["test_cases.id"],
            name=op.f("fk_traceability_links_test_case_id_test_cases"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_traceability_links_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_traceability_links")),
        sa.UniqueConstraint(
            "requirement_id", "test_case_id", name=op.f("uq_traceability_links_requirement_id")
        ),
    )
    op.create_index(
        "ix_traceability_links_project_status",
        "traceability_links",
        ["project_id", "approval_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_traceability_links_project_status", table_name="traceability_links")
    op.drop_table("traceability_links")
    op.drop_index(op.f("ix_test_case_import_runs_project_id"), table_name="test_case_import_runs")
    op.drop_table("test_case_import_runs")
    op.drop_table("test_case_steps")
    op.drop_index("ix_test_cases_project_status", table_name="test_cases")
    op.drop_table("test_cases")

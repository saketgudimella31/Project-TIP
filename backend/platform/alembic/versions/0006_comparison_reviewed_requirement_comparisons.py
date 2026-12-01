"""reviewed requirement comparisons"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_comparison"
down_revision: str | Sequence[str] | None = "0005_jira"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "requirement_matches",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("source_requirement_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_requirement_id", sa.Uuid(), nullable=True),
        sa.Column("jira_item_id", sa.Uuid(), nullable=True),
        sa.Column("comparison_source", sa.Unicode(length=32), nullable=False),
        sa.Column("match_method", sa.Unicode(length=64), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=False),
        sa.Column("explanation", sa.Unicode(length=2000), nullable=False),
        sa.Column("suggested_decision", sa.Unicode(length=64), nullable=False),
        sa.Column("review_status", sa.Unicode(length=32), nullable=False),
        sa.Column("reviewer_decision", sa.Unicode(length=32), nullable=True),
        sa.Column("reviewer_id", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Unicode(length=4000), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("candidate_version", sa.Integer(), nullable=False),
        sa.Column("model_identifier", sa.Unicode(length=255), nullable=False),
        sa.Column("model_version", sa.Unicode(length=255), nullable=False),
        sa.Column("deduplication_key", sa.String(length=64), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(candidate_requirement_id IS NOT NULL AND jira_item_id IS NULL) OR "
            "(candidate_requirement_id IS NULL AND jira_item_id IS NOT NULL)",
            name=op.f("ck_requirement_matches_candidate_target"),
        ),
        sa.CheckConstraint(
            "similarity_score >= 0 AND similarity_score <= 1",
            name=op.f("ck_requirement_matches_score_bounds"),
        ),
        sa.ForeignKeyConstraint(
            ["candidate_requirement_id"],
            ["requirements.id"],
            name=op.f("fk_requirement_matches_candidate_requirement_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_requirement_matches_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["jira_item_id"],
            ["jira_items.id"],
            name=op.f("fk_requirement_matches_jira_item_id_jira_items"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_requirement_matches_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"], ["users.id"], name=op.f("fk_requirement_matches_reviewer_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["source_requirement_id"],
            ["requirements.id"],
            name=op.f("fk_requirement_matches_source_requirement_id_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_requirement_matches_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_requirement_matches")),
        sa.UniqueConstraint(
            "deduplication_key", name=op.f("uq_requirement_matches_deduplication_key")
        ),
    )
    op.create_index(
        "ix_requirement_matches_project_source",
        "requirement_matches",
        ["project_id", "source_requirement_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_requirement_matches_project_source", table_name="requirement_matches")
    op.drop_table("requirement_matches")

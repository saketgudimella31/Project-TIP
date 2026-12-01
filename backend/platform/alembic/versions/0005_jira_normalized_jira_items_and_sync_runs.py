"""normalized jira items and sync runs"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_jira"
down_revision: str | Sequence[str] | None = "0004_requirements"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jira_items",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("issue_key", sa.Unicode(length=100), nullable=False),
        sa.Column("jira_project_key", sa.Unicode(length=50), nullable=False),
        sa.Column("issue_type", sa.Unicode(length=32), nullable=False),
        sa.Column("summary", sa.Unicode(length=1000), nullable=False),
        sa.Column("parent_key", sa.Unicode(length=100), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_jira_items_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_jira_items_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["users.id"], name=op.f("fk_jira_items_updated_by_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jira_items")),
        sa.UniqueConstraint("project_id", "issue_key", name=op.f("uq_jira_items_project_id")),
    )
    op.create_index(
        "ix_jira_items_parent", "jira_items", ["project_id", "parent_key"], unique=False
    )
    op.create_index(
        "ix_jira_items_project_type", "jira_items", ["project_id", "issue_type"], unique=False
    )
    op.create_table(
        "jira_sync_runs",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("jira_project_key", sa.Unicode(length=50), nullable=False),
        sa.Column("mode", sa.Unicode(length=16), nullable=False),
        sa.Column("items_synced", sa.Integer(), nullable=False),
        sa.Column("rejected_items", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.Unicode(length=100), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], name=op.f("fk_jira_sync_runs_created_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["background_jobs.id"],
            name=op.f("fk_jira_sync_runs_job_id_background_jobs"),
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_jira_sync_runs_project_id_projects")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jira_sync_runs")),
        sa.UniqueConstraint("job_id", name=op.f("uq_jira_sync_runs_job_id")),
    )
    op.create_index(
        "ix_jira_sync_runs_project_created",
        "jira_sync_runs",
        ["project_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_jira_sync_runs_project_created", table_name="jira_sync_runs")
    op.drop_table("jira_sync_runs")
    op.drop_index("ix_jira_items_project_type", table_name="jira_items")
    op.drop_index("ix_jira_items_parent", table_name="jira_items")
    op.drop_table("jira_items")

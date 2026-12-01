"""Add versioned projects without altering the foundation revision."""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import mssql

from alembic import op

revision: str = "0002_projects"
down_revision: str | Sequence[str] | None = "0001_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    timestamp = sa.DateTime(timezone=True).with_variant(mssql.DATETIMEOFFSET(), "mssql")
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Unicode(200), nullable=False),
        sa.Column("description", sa.UnicodeText(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", timestamp, nullable=False),
        sa.Column("updated_at", timestamp, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_projects"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_projects_created_by_users"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_projects_updated_by_users"),
    )
    op.create_index("ix_projects_archived_created_at", "projects", ["archived", "created_at"])
    op.create_index("ix_projects_name", "projects", ["name"])
    op.create_index("ix_projects_created_by", "projects", ["created_by"])


def downgrade() -> None:
    op.drop_index("ix_projects_created_by", table_name="projects")
    op.drop_index("ix_projects_name", table_name="projects")
    op.drop_index("ix_projects_archived_created_at", table_name="projects")
    op.drop_table("projects")

from uuid import UUID

from sqlalchemy import Boolean, Enum, ForeignKey, Integer, Unicode, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import Role
from app.db.base import Base, IdentifierMixin, TimestampMixin


class User(IdentifierMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("identity_provider", "external_subject"),)

    identity_provider: Mapped[str] = mapped_column(Unicode(128), nullable=False)
    external_subject: Mapped[str] = mapped_column(Unicode(256), nullable=False)
    display_name: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="user_role", native_enum=False, create_constraint=True, length=16),
        default=Role.VIEWER,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    __mapper_args__ = {"version_id_col": version}

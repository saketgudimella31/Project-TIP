from datetime import datetime
from typing import NoReturn
from uuid import UUID

from sqlalchemy import JSON, ForeignKey, Index, Unicode, event
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Mapped, Mapper, mapped_column

from app.core.time import utc_now
from app.db.base import Base, IdentifierMixin, UTCDateTime


class AuditEvent(IdentifierMixin, Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_entity", "entity_type", "entity_id", "created_at"),
        Index("ix_audit_events_request_id", "request_id"),
        Index("ix_audit_events_actor_id", "actor_id"),
    )

    event_type: Mapped[str] = mapped_column(Unicode(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(Unicode(80), nullable=False)
    entity_id: Mapped[UUID | None] = mapped_column(nullable=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    request_id: Mapped[UUID] = mapped_column(nullable=False)
    correlation_id: Mapped[UUID | None] = mapped_column(nullable=True)
    details: Mapped[dict[str, str | int | bool | None]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utc_now, nullable=False)


@event.listens_for(AuditEvent, "before_update")
@event.listens_for(AuditEvent, "before_delete")
def reject_audit_mutation(
    mapper: Mapper[AuditEvent], connection: Connection, target: AuditEvent
) -> NoReturn:
    # ORM guards complement, but do not replace, append-only database permissions.
    raise ValueError("Audit events are append-only.")

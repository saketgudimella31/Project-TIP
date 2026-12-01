from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.audit_event import AuditEvent
from app.services.context import OperationContext


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def record(
        self,
        event_type: str,
        entity_type: str,
        entity_id: UUID,
        context: OperationContext,
        details: dict[str, str | int | bool | None] | None = None,
    ) -> None:
        self.session.add(
            AuditEvent(
                event_type=event_type,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_id=context.identity.id,
                request_id=context.request_id,
                correlation_id=context.correlation_id,
                details=details or {},
            )
        )

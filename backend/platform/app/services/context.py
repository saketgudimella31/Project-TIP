from dataclasses import dataclass
from uuid import UUID

from app.schemas.identity import Identity


@dataclass(frozen=True)
class OperationContext:
    identity: Identity
    request_id: UUID
    correlation_id: UUID

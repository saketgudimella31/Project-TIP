from uuid import UUID

from pydantic import BaseModel

from app.schemas.source import JobRead


class WorkflowReceipt(BaseModel):
    run_id: UUID
    job: JobRead
    duplicate: bool = False

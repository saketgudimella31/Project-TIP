from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.constants import Role


class Identity(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    subject: str
    display_name: str
    roles: tuple[Role, ...]
    authentication_mode: Literal["development", "enterprise"]

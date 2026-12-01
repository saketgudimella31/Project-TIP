from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.common import PaginationParameters

ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: ProjectName
    description: str = Field(default="", max_length=10000)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    name: ProjectName | None = None
    description: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = self.model_fields_set - {"expected_version"}
        if not changes:
            raise ValueError("Provide at least one field to update.")
        if any(getattr(self, field) is None for field in changes):
            raise ValueError("Project fields cannot be set to null.")
        return self


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    archived: bool
    version: int
    created_by: UUID
    updated_by: UUID
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ProjectQuery(PaginationParameters):
    search: str | None = Field(default=None, max_length=200)
    archived: bool = False
    sort_by: Literal["name", "created_at", "updated_at"] = "created_at"
    sort_order: Literal["asc", "desc"] = "desc"

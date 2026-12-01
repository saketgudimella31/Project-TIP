from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import PaginationParameters
from app.services.file_security import normalize_path


class RepositoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["github", "gitlab"]
    url: str = Field(min_length=1, max_length=1000)
    reference: str | None = Field(default=None, min_length=1, max_length=255)

    @field_validator("reference")
    @classmethod
    def validate_reference(cls, value: str | None) -> str | None:
        if value is not None and (
            value != value.strip() or any(ord(character) < 32 for character in value)
        ):
            raise ValueError("Use a valid branch, tag, or commit reference.")
        return value


class RepositoryTreeRequest(RepositoryRequest, PaginationParameters):
    directory: str = Field(default="", max_length=1000)
    recursive: bool = False
    sort_by: Literal["path", "kind"] = "path"
    sort_order: Literal["asc", "desc"] = "asc"

    @field_validator("directory")
    @classmethod
    def validate_directory(cls, value: str) -> str:
        return normalize_path(value) if value else ""


class RepositorySelection(RepositoryRequest):
    paths: list[str] = Field(default_factory=list, max_length=5000)
    include_all: bool = False

    @field_validator("paths")
    @classmethod
    def validate_paths(cls, values: list[str]) -> list[str]:
        normalized = [normalize_path(value) for value in values]
        if len({value.casefold() for value in normalized}) != len(normalized):
            raise ValueError("Selected file paths must be unique.")
        return normalized

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if self.include_all == bool(self.paths):
            raise ValueError("Select explicit file paths or include_all, but not both.")
        return self


class RepositoryMetadata(BaseModel):
    provider: Literal["github", "gitlab"]
    url: str
    name: str
    default_branch: str
    selected_reference: str
    resolved_commit: str


class RepositoryEntry(BaseModel):
    path: str
    kind: Literal["file", "directory", "symlink", "submodule"]
    object_id: str
    size_bytes: int | None = None
    supported: bool = False


class RepositorySnapshot(BaseModel):
    metadata: RepositoryMetadata
    tree_id: str

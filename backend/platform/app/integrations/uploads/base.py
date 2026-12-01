from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Protocol

from app.core.exceptions import DomainError


@dataclass(frozen=True)
class FileCandidate:
    relative_path: str
    data: bytes
    declared_mime: str | None = None
    error: DomainError | None = None


class SourceInputProvider(Protocol):
    def files(self) -> AsyncGenerator[FileCandidate, None]: ...

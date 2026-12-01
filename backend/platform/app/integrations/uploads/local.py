import asyncio
import hashlib
from collections.abc import AsyncGenerator
from uuid import UUID

from pydantic import BaseModel

from app.core.source_errors import SourceConflictError
from app.integrations.uploads.base import FileCandidate
from app.services.upload_storage import UploadStorage


class StagedFile(BaseModel):
    relative_path: str
    staged_id: UUID
    size_bytes: int
    content_hash: str
    declared_mime: str | None = None


class LocalUploadProvider:
    def __init__(
        self, source_id: UUID, files: list[StagedFile], storage: UploadStorage, max_bytes: int
    ) -> None:
        self.source_id = source_id
        self.entries = files
        self.storage = storage
        self.max_bytes = max_bytes

    async def files(self) -> AsyncGenerator[FileCandidate, None]:
        for entry in self.entries:
            data = await self.storage.read(self.source_id, entry.staged_id, self.max_bytes)
            digest = await asyncio.to_thread(hashlib.sha256, data)
            if len(data) != entry.size_bytes or digest.hexdigest() != entry.content_hash:
                raise SourceConflictError()
            yield FileCandidate(entry.relative_path, data, entry.declared_mime)

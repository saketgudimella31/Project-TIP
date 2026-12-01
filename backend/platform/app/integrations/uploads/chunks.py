import asyncio
import hashlib
from collections.abc import AsyncGenerator
from itertools import groupby
from uuid import UUID

from app.core.source_errors import FileTooLargeError, SourceConflictError, UploadIncompleteError
from app.db.models.source import UploadPart
from app.integrations.uploads.base import FileCandidate
from app.services.upload_storage import UploadStorage


class ChunkUploadProvider:
    def __init__(
        self, source_id: UUID, parts: list[UploadPart], storage: UploadStorage, max_bytes: int
    ) -> None:
        self.source_id = source_id
        self.parts = parts
        self.storage = storage
        self.max_bytes = max_bytes

    async def files(self) -> AsyncGenerator[FileCandidate, None]:
        for path, group in groupby(self.parts, key=lambda part: part.relative_path):
            parts = list(group)
            if len(parts) != parts[0].total_chunks:
                raise UploadIncompleteError()
            content = bytearray()
            for expected_index, part in enumerate(parts):
                if part.chunk_index != expected_index or part.total_chunks != len(parts):
                    raise UploadIncompleteError()
                data = await self.storage.read(self.source_id, part.staged_id, self.max_bytes)
                digest = await asyncio.to_thread(hashlib.sha256, data)
                if len(data) != part.size_bytes or digest.hexdigest() != part.content_hash:
                    raise SourceConflictError()
                content.extend(data)
                if len(content) > self.max_bytes:
                    raise FileTooLargeError()
            digest = await asyncio.to_thread(hashlib.sha256, content)
            if parts[0].expected_file_hash and digest.hexdigest() != parts[0].expected_file_hash:
                raise SourceConflictError()
            yield FileCandidate(path, bytes(content))

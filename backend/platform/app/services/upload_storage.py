import asyncio
import hashlib
import shutil
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from app.core.source_errors import FileTooLargeError, SourceConflictError


@dataclass(frozen=True)
class StagedContent:
    staged_id: UUID
    size_bytes: int
    content_hash: str


class UploadStorage:
    def __init__(self, storage_path: str) -> None:
        self.root = Path(storage_path).absolute() / "incoming"

    def path(self, source_id: UUID, staged_id: UUID) -> Path:
        # Neither filenames nor ZIP/repository paths are ever used to build disk paths.
        path = self.root / source_id.hex / f"{staged_id.hex}.part"
        if self.root.is_symlink() or path.parent.is_symlink() or path.is_symlink():
            raise SourceConflictError()
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise SourceConflictError()
        return path

    async def write(
        self, source_id: UUID, staged_id: UUID, chunks: AsyncIterator[bytes], max_bytes: int
    ) -> StagedContent:
        path = await asyncio.to_thread(self.path, source_id, staged_id)
        await asyncio.to_thread(path.parent.mkdir, mode=0o700, parents=True, exist_ok=True)
        stream = await asyncio.to_thread(path.open, "xb")
        digest = hashlib.sha256()
        size = 0
        try:
            async for chunk in chunks:
                size += len(chunk)
                if size > max_bytes:
                    raise FileTooLargeError()
                await asyncio.to_thread(digest.update, chunk)
                await asyncio.to_thread(stream.write, chunk)
        except BaseException:
            await asyncio.to_thread(stream.close)
            await asyncio.to_thread(path.unlink, missing_ok=True)
            raise
        else:
            await asyncio.to_thread(stream.close)
        return StagedContent(staged_id, size, digest.hexdigest())

    async def read(self, source_id: UUID, staged_id: UUID, max_bytes: int) -> bytes:
        path = await asyncio.to_thread(self.path, source_id, staged_id)

        def read_bounded() -> bytes:
            with path.open("rb") as stream:
                data = stream.read(max_bytes + 1)
            if len(data) > max_bytes:
                raise FileTooLargeError()
            return data

        return await asyncio.to_thread(read_bounded)

    async def remove_part(self, source_id: UUID, staged_id: UUID) -> None:
        path = await asyncio.to_thread(self.path, source_id, staged_id)
        await asyncio.to_thread(path.unlink, missing_ok=True)

    async def cleanup(self, source_id: UUID) -> None:
        checked = await asyncio.to_thread(self.path, source_id, UUID(int=0))
        path = checked.parent

        def remove() -> None:
            try:
                shutil.rmtree(path)
            except FileNotFoundError:
                pass

        await asyncio.to_thread(remove)

    async def sweep(self, protected: set[UUID], cutoff: datetime) -> None:
        def remove_old_parts() -> None:
            if not self.root.exists() or self.root.is_symlink():
                return
            for directory in self.root.iterdir():
                if not directory.is_dir() or directory.is_symlink():
                    continue
                try:
                    source_id = UUID(hex=directory.name)
                except ValueError:
                    continue
                if source_id in protected:
                    continue
                for part in directory.glob("*.part"):
                    if not part.is_symlink() and part.stat().st_mtime < cutoff.timestamp():
                        part.unlink(missing_ok=True)
                try:
                    directory.rmdir()
                except OSError:
                    pass

        await asyncio.to_thread(remove_old_parts)

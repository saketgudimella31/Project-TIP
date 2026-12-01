import hashlib
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.source_errors import FileTooLargeError, SourceConflictError
from app.integrations.uploads.local import LocalUploadProvider, StagedFile
from app.services.upload_storage import UploadStorage


async def content_chunks() -> AsyncIterator[bytes]:
    yield b"part-one"
    yield b"part-two"


async def test_staging_has_uuid_only_paths_and_cleanup(tmp_path: Path) -> None:
    storage = UploadStorage(str(tmp_path))
    source_id, staged_id = uuid4(), uuid4()
    saved = await storage.write(source_id, staged_id, content_chunks(), 100)
    assert saved.content_hash == hashlib.sha256(b"part-onepart-two").hexdigest()
    assert await storage.read(source_id, staged_id, 100) == b"part-onepart-two"
    assert storage.path(source_id, staged_id).name == staged_id.hex + ".part"
    await storage.cleanup(source_id)
    assert not storage.path(source_id, staged_id).exists()


async def test_failed_staging_removes_partial_bytes(tmp_path: Path) -> None:
    storage = UploadStorage(str(tmp_path))
    source_id, staged_id = uuid4(), uuid4()
    with pytest.raises(FileTooLargeError):
        await storage.write(source_id, staged_id, content_chunks(), 10)
    assert not storage.path(source_id, staged_id).exists()


async def test_local_provider_revalidates_staged_hashes(tmp_path: Path) -> None:
    storage = UploadStorage(str(tmp_path))
    source_id, staged_id = uuid4(), uuid4()
    saved = await storage.write(source_id, staged_id, content_chunks(), 100)
    manifest = [
        StagedFile(
            relative_path="app/main.py",
            staged_id=staged_id,
            size_bytes=saved.size_bytes,
            content_hash=saved.content_hash,
        )
    ]
    provider = LocalUploadProvider(source_id, manifest, storage, 100)
    assert [candidate.relative_path async for candidate in provider.files()] == ["app/main.py"]
    storage.path(source_id, staged_id).write_bytes(b"tampered")
    with pytest.raises(SourceConflictError):
        _ = [candidate async for candidate in provider.files()]

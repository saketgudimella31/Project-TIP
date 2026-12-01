import asyncio
import stat
import struct
import zipfile
from collections.abc import AsyncGenerator
from pathlib import Path

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.source_errors import FileTooLargeError, UnsafeArchiveError
from app.integrations.uploads.base import FileCandidate
from app.services.file_security import FileValidator, normalize_path, path_key


class ZipUploadProvider:
    def __init__(self, path: Path, settings: Settings) -> None:
        self.path = path
        self.settings = settings

    def _open_checked(self) -> zipfile.ZipFile:
        # Bound central-directory metadata before ZipFile allocates one object per entry.
        with self.path.open("rb") as stream:
            stream.seek(0, 2)
            size = stream.tell()
            if size > self.settings.max_upload_size_mb * 1024 * 1024:
                raise UnsafeArchiveError()
            stream.seek(max(0, size - 65557))
            tail = stream.read()
        offset = tail.rfind(b"PK\x05\x06")
        if offset < 0 or offset + 22 > len(tail):
            raise UnsafeArchiveError()
        (
            _,
            disk,
            directory_disk,
            disk_count,
            count,
            directory_size,
            directory_offset,
            comment_size,
        ) = struct.unpack_from("<4s4H2LH", tail, offset)
        if (
            disk
            or directory_disk
            or disk_count != count
            or count == 65535
            or count > self.settings.max_archive_files * 2
            or directory_size > self.settings.max_archive_files * 2048
            or directory_offset + directory_size > size
            or offset + 22 + comment_size != len(tail)
            or (offset >= 20 and tail[offset - 20 : offset - 16] == b"PK\x06\x07")
        ):
            raise UnsafeArchiveError()
        archive = zipfile.ZipFile(self.path)
        try:
            entries = archive.infolist()
            if len(entries) != count:
                raise UnsafeArchiveError()
            total_bytes = 0
            file_count = 0
            seen: set[str] = set()
            for entry in entries:
                normalized = normalize_path(
                    entry.filename.rstrip("/") if entry.is_dir() else entry.filename
                )
                key = path_key(normalized)
                mode = (entry.external_attr >> 16) & 0xFFFF
                if (
                    key in seen
                    or stat.S_ISLNK(mode)
                    or (stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR})
                    or entry.flag_bits & 1
                    or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    or entry.file_size / max(entry.compress_size, 1)
                    > self.settings.max_archive_compression_ratio
                ):
                    raise UnsafeArchiveError()
                seen.add(key)
                total_bytes += entry.file_size
                file_count += not entry.is_dir()
            if (
                file_count > self.settings.max_archive_files
                or total_bytes > self.settings.max_archive_extracted_size_mb * 1024 * 1024
            ):
                raise UnsafeArchiveError()
            return archive
        except Exception:
            archive.close()
            raise

    async def files(self) -> AsyncGenerator[FileCandidate, None]:
        archive: zipfile.ZipFile | None = None
        validator = FileValidator(self.settings)
        try:
            archive = await asyncio.to_thread(self._open_checked)
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                path = normalize_path(entry.filename)
                if entry.file_size > self.settings.max_file_size_mb * 1024 * 1024:
                    yield FileCandidate(path, b"", error=FileTooLargeError())
                    continue
                try:
                    validator.validate_path(path)
                except DomainError as error:
                    yield FileCandidate(path, b"", error=error)
                    continue

                def read_member(
                    member_archive: zipfile.ZipFile, member_info: zipfile.ZipInfo
                ) -> bytes:
                    with member_archive.open(member_info) as member:
                        return member.read(self.settings.max_file_size_mb * 1024 * 1024 + 1)

                data = await asyncio.to_thread(read_member, archive, entry)
                yield FileCandidate(path, data)
        except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, struct.error):
            raise UnsafeArchiveError() from None
        finally:
            if archive is not None:
                await asyncio.to_thread(archive.close)

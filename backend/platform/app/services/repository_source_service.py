from collections.abc import AsyncGenerator
from pathlib import PurePosixPath

import httpx

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.source_errors import RepositoryAccessError, UnsupportedFileTypeError
from app.core.source_types import SourceKind
from app.db.models.source import SourceConnection
from app.integrations.repositories.base import RepositoryProvider, parse_repository
from app.integrations.repositories.github import GitHubRepositoryProvider
from app.integrations.repositories.gitlab import GitLabRepositoryProvider
from app.integrations.uploads.base import FileCandidate, SourceInputProvider
from app.schemas.repository import (
    RepositoryEntry,
    RepositoryMetadata,
    RepositoryRequest,
    RepositorySnapshot,
    RepositoryTreeRequest,
)


class RepositoryFileProvider:
    def __init__(
        self,
        provider: RepositoryProvider,
        snapshot: RepositorySnapshot,
        entries: list[RepositoryEntry],
        paths: list[str],
        include_all: bool,
        max_cache_bytes: int,
    ) -> None:
        self.provider = provider
        self.snapshot = snapshot
        self.entries = entries
        self.paths = paths
        self.include_all = include_all
        self.max_cache_bytes = max_cache_bytes

    async def files(self) -> AsyncGenerator[FileCandidate, None]:
        by_path = {entry.path: entry for entry in self.entries}
        selected = (
            [entry.path for entry in self.entries if entry.kind != "directory"]
            if self.include_all
            else self.paths
        )
        cache: dict[str, bytes] = {}
        cache_bytes = 0
        for path in selected:
            entry = by_path.get(path)
            if entry is None:
                yield FileCandidate(path, b"", error=RepositoryAccessError())
                continue
            if entry.kind != "file" or not entry.supported:
                yield FileCandidate(path, b"", error=UnsupportedFileTypeError())
                continue
            try:
                data = cache.get(entry.object_id)
                if data is None:
                    data = await self.provider.file(self.snapshot, entry)
                    while cache and cache_bytes + len(data) > self.max_cache_bytes:
                        cache_bytes -= len(cache.pop(next(iter(cache))))
                    if len(data) <= self.max_cache_bytes:
                        cache[entry.object_id] = data
                        cache_bytes += len(data)
                yield FileCandidate(path, data)
            except DomainError as error:
                yield FileCandidate(path, b"", error=error)


class RepositorySourceService:
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.settings = settings
        self.client = client

    def provider(self, request: RepositoryRequest) -> RepositoryProvider:
        address = parse_repository(request, self.settings)
        if request.provider == "github":
            return GitHubRepositoryProvider(self.client, address, self.settings)
        return GitLabRepositoryProvider(self.client, address, self.settings)

    async def validate(self, request: RepositoryRequest) -> RepositoryMetadata:
        return (await self.provider(request).metadata(request.reference)).metadata

    async def tree(self, request: RepositoryTreeRequest) -> tuple[list[RepositoryEntry], int]:
        provider = self.provider(request)
        snapshot = await provider.metadata(request.reference)
        entries = await provider.tree(snapshot)
        if request.directory:
            entries = [entry for entry in entries if entry.path.startswith(request.directory + "/")]
        if not request.recursive:
            parent = request.directory or "."
            entries = [
                entry for entry in entries if str(PurePosixPath(entry.path).parent) == parent
            ]
        entries.sort(
            key=lambda entry: (getattr(entry, request.sort_by), entry.path),
            reverse=request.sort_order == "desc",
        )
        start = (request.page - 1) * request.page_size
        return entries[start : start + request.page_size], len(entries)

    async def resolve(self, source: SourceConnection) -> tuple[SourceInputProvider, str]:
        request = RepositoryRequest(
            provider="github" if source.kind == SourceKind.GITHUB else "gitlab",
            url=source.repository_url or "",
            reference=source.resolved_commit or source.reference,
        )
        provider = self.provider(request)
        snapshot = await provider.metadata(request.reference)
        entries = await provider.tree(snapshot)
        if len({entry.path.casefold() for entry in entries}) != len(entries):
            raise RepositoryAccessError()
        selected = RepositoryFileProvider(
            provider,
            snapshot,
            entries,
            source.selected_paths,
            source.include_all,
            self.settings.max_file_size_mb * 2 * 1024 * 1024,
        )
        return selected, snapshot.metadata.resolved_commit

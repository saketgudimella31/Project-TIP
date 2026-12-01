import base64
import binascii
from collections import deque
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.source_errors import RepositoryAccessError
from app.integrations.repositories.base import RepositoryAddress, RepositoryHTTP, validated
from app.schemas.repository import RepositoryEntry, RepositoryMetadata, RepositorySnapshot
from app.services.file_security import FileValidator, normalize_path


class GitHubMetadata(BaseModel):
    default_branch: str = Field(min_length=1)


class GitHubObject(BaseModel):
    sha: str = Field(pattern=r"^[a-fA-F0-9]{40,64}$")


class GitHubCommitBody(BaseModel):
    tree: GitHubObject


class GitHubCommit(GitHubObject):
    commit: GitHubCommitBody


class GitHubTreeEntry(GitHubObject):
    path: str
    type: Literal["blob", "tree", "commit"]
    mode: str
    size: int | None = Field(default=None, ge=0)


class GitHubTree(BaseModel):
    tree: list[GitHubTreeEntry]
    truncated: bool = False


class GitHubBlob(BaseModel):
    encoding: Literal["base64"]
    content: str
    size: int = Field(ge=0)


class GitHubRepositoryProvider:
    def __init__(
        self, client: httpx.AsyncClient, address: RepositoryAddress, settings: Settings
    ) -> None:
        self.address = address
        self.settings = settings
        self.http = RepositoryHTTP(client, address, settings)
        self.prefix = f"/repos/{quote(address.namespace, safe='')}/{quote(address.name, safe='')}"
        self.validator = FileValidator(settings)

    async def metadata(self, reference: str | None) -> RepositorySnapshot:
        raw, _ = await self.http.json(self.prefix)
        metadata = validated(GitHubMetadata, raw)
        selected = reference or metadata.default_branch
        raw_commit, _ = await self.http.json(f"{self.prefix}/commits/{quote(selected, safe='')}")
        commit = validated(GitHubCommit, raw_commit)
        return RepositorySnapshot(
            metadata=RepositoryMetadata(
                provider="github",
                url=self.address.url,
                name=self.address.name,
                default_branch=metadata.default_branch,
                selected_reference=selected,
                resolved_commit=commit.sha,
            ),
            tree_id=commit.commit.tree.sha,
        )

    def entry(self, raw: GitHubTreeEntry, prefix: str = "") -> RepositoryEntry:
        path = normalize_path(prefix + raw.path)
        kind: Literal["file", "directory", "symlink", "submodule"] = "file"
        if raw.type == "tree":
            kind = "directory"
        elif raw.mode == "120000":
            kind = "symlink"
        elif raw.type == "commit" or raw.mode == "160000":
            kind = "submodule"
        supported = False
        if kind == "file":
            try:
                self.validator.validate_path(path)
                supported = (
                    raw.size is None or raw.size <= self.settings.max_file_size_mb * 1024 * 1024
                )
            except DomainError:
                pass
        return RepositoryEntry(
            path=path, kind=kind, object_id=raw.sha, size_bytes=raw.size, supported=supported
        )

    async def tree(self, snapshot: RepositorySnapshot) -> list[RepositoryEntry]:
        raw, _ = await self.http.json(
            f"{self.prefix}/git/trees/{snapshot.tree_id}", {"recursive": 1}
        )
        tree = validated(GitHubTree, raw)
        if not tree.truncated:
            if len(tree.tree) > self.settings.repository_max_entries:
                raise RepositoryAccessError()
            return [self.entry(entry) for entry in tree.tree]
        result: list[RepositoryEntry] = []
        pending = deque([("", snapshot.tree_id)])
        while pending:
            prefix, tree_id = pending.popleft()
            raw, _ = await self.http.json(f"{self.prefix}/git/trees/{tree_id}")
            directory = validated(GitHubTree, raw)
            if directory.truncated:
                raise RepositoryAccessError()
            for raw_entry in directory.tree:
                entry = self.entry(raw_entry, prefix)
                result.append(entry)
                if len(result) > self.settings.repository_max_entries:
                    raise RepositoryAccessError()
                if entry.kind == "directory":
                    pending.append((entry.path + "/", entry.object_id))
        return result

    async def file(self, snapshot: RepositorySnapshot, entry: RepositoryEntry) -> bytes:
        raw, _ = await self.http.json(f"{self.prefix}/git/blobs/{entry.object_id}")
        blob = validated(GitHubBlob, raw)
        if blob.size > self.settings.max_file_size_mb * 1024 * 1024:
            raise RepositoryAccessError()
        try:
            content = base64.b64decode("".join(blob.content.split()), validate=True)
        except (binascii.Error, ValueError):
            raise RepositoryAccessError() from None
        if len(content) != blob.size:
            raise RepositoryAccessError()
        return content

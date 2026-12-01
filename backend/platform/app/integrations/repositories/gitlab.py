from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, RootModel

from app.core.config import Settings
from app.core.exceptions import DomainError
from app.core.source_errors import RepositoryAccessError
from app.integrations.repositories.base import RepositoryAddress, RepositoryHTTP, validated
from app.schemas.repository import RepositoryEntry, RepositoryMetadata, RepositorySnapshot
from app.services.file_security import FileValidator, normalize_path


class GitLabMetadata(BaseModel):
    default_branch: str = Field(min_length=1)


class GitLabCommit(BaseModel):
    id: str = Field(pattern=r"^[a-fA-F0-9]{40,64}$")


class GitLabTreeEntry(GitLabCommit):
    path: str
    type: Literal["blob", "tree", "commit"]
    mode: str


class GitLabTree(RootModel[list[GitLabTreeEntry]]):
    pass


class GitLabRepositoryProvider:
    def __init__(
        self, client: httpx.AsyncClient, address: RepositoryAddress, settings: Settings
    ) -> None:
        self.address = address
        self.settings = settings
        self.http = RepositoryHTTP(client, address, settings)
        self.prefix = f"/projects/{quote(address.namespace + '/' + address.name, safe='')}"
        self.validator = FileValidator(settings)

    async def metadata(self, reference: str | None) -> RepositorySnapshot:
        raw, _ = await self.http.json(self.prefix)
        metadata = validated(GitLabMetadata, raw)
        selected = reference or metadata.default_branch
        raw, _ = await self.http.json(
            f"{self.prefix}/repository/commits/{quote(selected, safe='')}"
        )
        commit = validated(GitLabCommit, raw)
        return RepositorySnapshot(
            metadata=RepositoryMetadata(
                provider="gitlab",
                url=self.address.url,
                name=self.address.name,
                default_branch=metadata.default_branch,
                selected_reference=selected,
                resolved_commit=commit.id,
            ),
            tree_id=commit.id,
        )

    async def tree(self, snapshot: RepositorySnapshot) -> list[RepositoryEntry]:
        page = 1
        result: list[RepositoryEntry] = []
        while True:
            raw, headers = await self.http.json(
                f"{self.prefix}/repository/tree",
                {
                    "ref": snapshot.metadata.resolved_commit,
                    "recursive": "true",
                    "per_page": 100,
                    "page": page,
                },
            )
            entries = validated(GitLabTree, raw).root
            for entry in entries:
                path = normalize_path(entry.path)
                kind: Literal["file", "directory", "symlink", "submodule"] = "file"
                if entry.type == "tree":
                    kind = "directory"
                elif entry.mode == "120000":
                    kind = "symlink"
                elif entry.type == "commit" or entry.mode == "160000":
                    kind = "submodule"
                supported = False
                if kind == "file":
                    try:
                        self.validator.validate_path(path)
                        supported = True
                    except DomainError:
                        pass
                result.append(
                    RepositoryEntry(path=path, kind=kind, object_id=entry.id, supported=supported)
                )
                if len(result) > self.settings.repository_max_entries:
                    raise RepositoryAccessError()
            next_page = headers.get("X-Next-Page")
            if next_page is not None:
                if not next_page:
                    break
                if not next_page.isdigit() or int(next_page) != page + 1:
                    raise RepositoryAccessError()
                page = int(next_page)
            elif len(entries) < 100:
                break
            else:
                page += 1
        return result

    async def file(self, snapshot: RepositorySnapshot, entry: RepositoryEntry) -> bytes:
        content, _ = await self.http.request(
            f"{self.prefix}/repository/files/{quote(entry.path, safe='')}/raw",
            {"ref": snapshot.metadata.resolved_commit},
        )
        if len(content) > self.settings.max_file_size_mb * 1024 * 1024:
            raise RepositoryAccessError()
        return content

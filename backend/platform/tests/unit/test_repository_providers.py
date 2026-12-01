import base64

import httpx
import pytest

from app.core.config import Settings
from app.core.source_errors import (
    InvalidRepositoryURLError,
    RepositoryAccessError,
    RepositoryConfigurationError,
    RepositoryRateLimitError,
)
from app.integrations.repositories.base import parse_repository
from app.schemas.repository import RepositoryRequest, RepositorySelection, RepositoryTreeRequest
from app.services.repository_source_service import RepositorySourceService

COMMIT = "a" * 40
TREE = "b" * 40
BLOB = "c" * 40


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/org/repo",
        "https://user:secret@github.com/org/repo",
        "https://github.com.evil.test/org/repo",
        "https://127.0.0.1/org/repo",
        "https://github.com/org/repo?token=value",
        "https://github.com/org/../repo",
        "https://github.com/org/repo/tree/main",
    ],
)
def test_repository_urls_cannot_redirect_backend_requests(url: str) -> None:
    with pytest.raises(InvalidRepositoryURLError):
        parse_repository(
            RepositoryRequest(provider="github", url=url),
            Settings(_env_file=None, github_enabled=True),
        )


def test_disabled_repository_configuration_is_safe() -> None:
    with pytest.raises(RepositoryConfigurationError):
        parse_repository(
            RepositoryRequest(provider="github", url="https://github.com/org/repo"),
            Settings(_env_file=None),
        )


def test_gitlab_group_paths_and_selection_validation() -> None:
    settings = Settings(
        _env_file=None, gitlab_enabled=True, gitlab_base_url="https://gitlab.example.test/api/v4"
    )
    address = parse_repository(
        RepositoryRequest(provider="gitlab", url="https://gitlab.example.test/team/group/repo.git"),
        settings,
    )
    assert address.namespace == "team/group"
    with pytest.raises(ValueError):
        RepositorySelection(
            provider="github", url="https://github.com/org/repo", paths=["app.py"], include_all=True
        )


async def test_github_metadata_tree_and_content_use_pinned_commit() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path.endswith("/repos/org/repo"):
            return httpx.Response(200, json={"default_branch": "main"})
        if "/commits/" in request.url.path:
            return httpx.Response(200, json={"sha": COMMIT, "commit": {"tree": {"sha": TREE}}})
        if "/git/trees/" in request.url.path:
            assert request.url.path.endswith(TREE)
            return httpx.Response(
                200,
                json={
                    "truncated": False,
                    "tree": [
                        {"path": "app.py", "type": "blob", "sha": BLOB, "mode": "100644", "size": 8}
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "encoding": "base64",
                "content": base64.b64encode(b"value=1\n").decode(),
                "size": 8,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = RepositorySourceService(Settings(_env_file=None, github_enabled=True), client)
        request = RepositoryRequest(
            provider="github", url="https://github.com/org/repo", reference="main"
        )
        provider = service.provider(request)
        snapshot = await provider.metadata(request.reference)
        assert snapshot.metadata.resolved_commit == COMMIT
        entries = await provider.tree(snapshot)
        assert entries[0].supported
        assert await provider.file(snapshot, entries[0]) == b"value=1\n"
    assert len(seen) == 4


async def test_gitlab_tree_follows_pagination_and_preserves_paths() -> None:
    pages: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if "/repository/commits/" in request.url.path:
            return httpx.Response(200, json={"id": COMMIT})
        if request.url.path.endswith("/repository/tree"):
            assert request.url.params["ref"] == COMMIT
            page = request.url.params["page"]
            pages.append(page)
            return httpx.Response(
                200,
                headers={"X-Next-Page": "2" if page == "1" else ""},
                json=[{"id": BLOB, "path": f"app/file{page}.py", "type": "blob", "mode": "100644"}],
            )
        return httpx.Response(200, json={"default_branch": "main"})

    settings = Settings(
        _env_file=None, gitlab_enabled=True, gitlab_base_url="https://gitlab.example.test/api/v4"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        entries, total = await RepositorySourceService(settings, client).tree(
            RepositoryTreeRequest(
                provider="gitlab", url="https://gitlab.example.test/group/repo", recursive=True
            )
        )
    assert pages == ["1", "2"]
    assert total == 2
    assert [entry.path for entry in entries] == ["app/file1.py", "app/file2.py"]


@pytest.mark.parametrize("status", [401, 403, 404, 500, 302])
async def test_repository_errors_never_expose_upstream_payloads(status: int) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text="authorization-secret-canary")
        )
    ) as client:
        service = RepositorySourceService(
            Settings(_env_file=None, github_enabled=True, repository_max_retries=0), client
        )
        with pytest.raises(RepositoryAccessError) as captured:
            await service.validate(
                RepositoryRequest(provider="github", url="https://github.com/org/repo")
            )
        assert "canary" not in str(captured.value)


async def test_repository_rate_limit_honors_long_retry_after_without_waiting() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                429, headers={"Retry-After": "120"}, text="secret-canary"
            )
        )
    ) as client:
        service = RepositorySourceService(Settings(_env_file=None, github_enabled=True), client)
        with pytest.raises(RepositoryRateLimitError):
            await service.validate(
                RepositoryRequest(provider="github", url="https://github.com/org/repo")
            )


async def test_repository_invalid_json_is_translated() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, text="not-json-secret-canary")
        )
    ) as client:
        service = RepositorySourceService(Settings(_env_file=None, github_enabled=True), client)
        with pytest.raises(RepositoryAccessError):
            await service.validate(
                RepositoryRequest(provider="github", url="https://github.com/org/repo")
            )

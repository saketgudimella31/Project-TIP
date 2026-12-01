import asyncio
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.core.source_errors import (
    InvalidRepositoryURLError,
    RepositoryAccessError,
    RepositoryConfigurationError,
    RepositoryRateLimitError,
)
from app.schemas.repository import RepositoryEntry, RepositoryRequest, RepositorySnapshot


@dataclass(frozen=True)
class RepositoryAddress:
    provider: str
    namespace: str
    name: str
    url: str
    api_base: str


def parse_repository(request: RepositoryRequest, settings: Settings) -> RepositoryAddress:
    configured = (
        settings.github_base_url if request.provider == "github" else settings.gitlab_base_url
    )
    enabled = settings.github_enabled if request.provider == "github" else settings.gitlab_enabled
    if not enabled or not configured:
        raise RepositoryConfigurationError()
    api = urlsplit(configured)
    parsed = urlsplit(request.url)
    try:
        ports_valid = api.port in {None, 443} and parsed.port in {None, 443}
    except ValueError:
        raise InvalidRepositoryURLError() from None
    expected_host = (
        "github.com"
        if api.hostname == "api.github.com" and request.provider == "github"
        else api.hostname
    )
    if (
        api.scheme != "https"
        or not api.hostname
        or api.username
        or api.password
        or api.query
        or api.fragment
        or parsed.scheme != "https"
        or parsed.hostname != expected_host
        or not ports_valid
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or any(character.isspace() or ord(character) < 32 for character in request.url)
    ):
        raise InvalidRepositoryURLError()
    path = parsed.path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    segments = path.split("/")
    if len(segments) < 2 or (request.provider == "github" and len(segments) != 2):
        raise InvalidRepositoryURLError()
    if any(
        segment in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9_.-]+", segment)
        for segment in segments
    ):
        raise InvalidRepositoryURLError()
    return RepositoryAddress(
        request.provider,
        "/".join(segments[:-1]),
        segments[-1],
        f"https://{expected_host}/{'/'.join(segments)}",
        configured.rstrip("/"),
    )


class RepositoryProvider(Protocol):
    async def metadata(self, reference: str | None) -> RepositorySnapshot: ...

    async def tree(self, snapshot: RepositorySnapshot) -> list[RepositoryEntry]: ...

    async def file(self, snapshot: RepositorySnapshot, entry: RepositoryEntry) -> bytes: ...


class RepositoryHTTP:
    def __init__(
        self, client: httpx.AsyncClient, address: RepositoryAddress, settings: Settings
    ) -> None:
        self.client = client
        self.address = address
        self.settings = settings
        self.requests = 0

    async def request(
        self, path: str, params: dict[str, str | int] | None = None
    ) -> tuple[bytes, httpx.Headers]:
        for attempt in range(self.settings.repository_max_retries + 1):
            self.requests += 1
            if self.requests > self.settings.repository_max_requests:
                raise RepositoryAccessError()
            try:
                async with self.client.stream(
                    "GET",
                    self.address.api_base + path,
                    params=params,
                    follow_redirects=False,
                    timeout=self.settings.repository_timeout_seconds,
                    headers={"Accept": "application/json", "User-Agent": "TIP-Backend"},
                ) as response:
                    status = response.status_code
                    rate_limited = status == 429 or (
                        status == 403 and response.headers.get("X-RateLimit-Remaining") == "0"
                    )
                    retryable = rate_limited or status >= 500
                    if status >= 300 and not retryable:
                        raise RepositoryAccessError()
                    if not retryable:
                        limit = self.settings.repository_response_limit_mb * 1024 * 1024
                        declared = response.headers.get("Content-Length")
                        if declared and (not declared.isdigit() or int(declared) > limit):
                            raise RepositoryAccessError()
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > limit:
                                raise RepositoryAccessError()
                        return bytes(body), response.headers
                    delay = 0.1 * 2**attempt
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            delay = max(0.0, float(retry_after))
                        except ValueError:
                            try:
                                delay = max(
                                    0.0,
                                    (
                                        parsedate_to_datetime(retry_after) - datetime.now(UTC)
                                    ).total_seconds(),
                                )
                            except (ValueError, TypeError, OverflowError):
                                delay = 5.0
                    if attempt >= self.settings.repository_max_retries or delay > 5:
                        raise (
                            RepositoryRateLimitError() if rate_limited else RepositoryAccessError()
                        )
                await asyncio.sleep(delay)
            except (httpx.HTTPError, OSError):
                if attempt >= self.settings.repository_max_retries:
                    raise RepositoryAccessError() from None
                await asyncio.sleep(0.1 * 2**attempt)
        raise RepositoryAccessError()

    async def json(
        self, path: str, params: dict[str, str | int] | None = None
    ) -> tuple[Any, httpx.Headers]:
        content, headers = await self.request(path, params)
        try:
            return json.loads(content), headers
        except (ValueError, UnicodeDecodeError):
            raise RepositoryAccessError() from None


def validated[ModelT: BaseModel](model: type[ModelT], data: object) -> ModelT:
    try:
        return model.model_validate(data)
    except ValidationError:
        raise RepositoryAccessError() from None

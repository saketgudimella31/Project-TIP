import asyncio
import json
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

import httpx
from pydantic import ValidationError

from app.core.config import Settings
from app.integrations.jira.auth import JiraAuthenticationStrategy, jira_authentication
from app.integrations.jira.exceptions import (
    JiraAuthenticationError,
    JiraAuthorizationError,
    JiraConfigurationError,
    JiraInvalidRequestError,
    JiraRateLimitError,
    JiraResourceNotFoundError,
    JiraResponseError,
    JiraUnavailableError,
)
from app.integrations.jira.mapper import JiraFieldMapper
from app.integrations.llm.base import ProviderHealth
from app.schemas.jira import (
    JiraIssueType,
    JiraPage,
    JiraProject,
    JiraSearchRequest,
    JiraType,
    NormalizedJiraIssue,
)


def controlled_jql(query: JiraSearchRequest, *, epic_issue_type_id: str = "") -> str:
    result = "project = " + json.dumps(query.project_key)
    result += (
        " AND issuetype IN ("
        + ", ".join(
            json.dumps(
                epic_issue_type_id
                if kind == JiraIssueType.EPIC and epic_issue_type_id
                else kind.value
            )
            for kind in query.issue_types
        )
        + ")"
    )
    if query.text:
        result += " AND text ~ " + json.dumps(query.text)
    if query.updated_since:
        result += " AND updated >= " + json.dumps(
            query.updated_since.astimezone(UTC).strftime("%Y-%m-%d %H:%M")
        )
    return result + " ORDER BY key ASC"


class JiraReader(Protocol):
    async def health(self) -> ProviderHealth: ...
    async def projects(self, page: int, page_size: int) -> tuple[list[JiraProject], int]: ...
    async def issue_types(self, project_key: str) -> list[JiraType]: ...
    async def search(self, query: JiraSearchRequest, token: str | None = None) -> JiraPage: ...
    async def issue(self, key: str) -> NormalizedJiraIssue: ...


class JiraClient:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        authentication: JiraAuthenticationStrategy | None = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.authentication = authentication or jira_authentication(settings)
        self.mapper = JiraFieldMapper(settings)

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> object:
        base = urlsplit(self.settings.jira_base_url)
        if (
            base.scheme != "https"
            or not base.hostname
            or base.username
            or base.password
            or base.query
            or base.fragment
        ):
            raise JiraConfigurationError()
        auth = self.authentication.authentication()
        for attempt in range(self.settings.jira_max_retries + 1):
            try:
                async with self.client.stream(
                    method,
                    self.settings.jira_base_url.rstrip("/")
                    + "/rest/api/"
                    + self.settings.jira_api_version
                    + path,
                    params=params,
                    json=payload,
                    auth=auth,
                    headers={"Accept": "application/json"},
                    timeout=self.settings.jira_request_timeout_seconds,
                    follow_redirects=False,
                ) as response:
                    errors = {
                        400: JiraInvalidRequestError,
                        401: JiraAuthenticationError,
                        403: JiraAuthorizationError,
                        404: JiraResourceNotFoundError,
                    }
                    if response.status_code in errors:
                        raise errors[response.status_code]()
                    retryable = response.status_code == 429 or response.status_code >= 500
                    if not retryable and response.status_code >= 300:
                        raise JiraResponseError()
                    if not retryable:
                        body = bytearray()
                        async for chunk in response.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > 16 * 1024 * 1024:
                                raise JiraResponseError()
                        try:
                            return json.loads(body)
                        except (ValueError, UnicodeDecodeError):
                            raise JiraResponseError() from None
                    delay = 0.1 * 2**attempt
                    header = response.headers.get("Retry-After")
                    if header:
                        try:
                            delay = max(0.0, float(header))
                        except ValueError:
                            try:
                                delay = max(
                                    0.0,
                                    (
                                        parsedate_to_datetime(header) - datetime.now(UTC)
                                    ).total_seconds(),
                                )
                            except (ValueError, TypeError, OverflowError):
                                delay = 6
                    if attempt == self.settings.jira_max_retries or delay > 5:
                        raise (
                            JiraRateLimitError()
                            if response.status_code == 429
                            else JiraUnavailableError()
                        )
                await asyncio.sleep(delay)
            except httpx.HTTPError:
                if attempt == self.settings.jira_max_retries:
                    raise JiraUnavailableError() from None
                await asyncio.sleep(0.1 * 2**attempt)
        raise JiraUnavailableError()

    async def health(self) -> ProviderHealth:
        await self.request("GET", "/myself")
        return ProviderHealth(
            provider="jira",
            mode="live",
            configured=True,
            connected=True,
            message="Jira API linked in read-only mode.",
        )

    async def projects(self, page: int, page_size: int) -> tuple[list[JiraProject], int]:
        server_api = self.settings.jira_api_version == "2"
        if server_api:
            data = await self.request("GET", "/project")
        else:
            data = await self.request(
                "GET",
                "/project/search",
                params={
                    "startAt": (page - 1) * page_size,
                    "maxResults": page_size,
                    "orderBy": "key",
                },
            )
        try:
            if server_api:
                if not isinstance(data, list):
                    raise ValueError()
                values, total = data, len(data)
            else:
                if not isinstance(data, dict):
                    raise ValueError()
                values, total = data["values"], int(data["total"])
            projects = [
                JiraProject(id=str(item["id"]), key=item["key"], name=item["name"], mode="live")
                for item in values
            ]
            if server_api:
                projects.sort(key=lambda project: project.key)
                start = (page - 1) * page_size
                projects = projects[start : start + page_size]
            return projects, total
        except (ValueError, KeyError, TypeError, ValidationError):
            raise JiraResponseError() from None

    async def issue_types(self, project_key: str) -> list[JiraType]:
        server_api = self.settings.jira_api_version == "2"
        project = await self.request(
            "GET",
            "/project/" + quote(project_key, safe=""),
            params={"expand": "issueTypes"} if server_api else None,
        )
        if not isinstance(project, dict) or "id" not in project:
            raise JiraResponseError()
        if server_api:
            data = project.get("issueTypes")
        else:
            data = await self.request(
                "GET", "/issuetype/project", params={"projectId": str(project["id"])}
            )
        if not isinstance(data, list):
            raise JiraResponseError()
        result = []
        for item in data:
            if isinstance(item, dict):
                kind = self.mapper.issue_type(item)
                if kind is not None:
                    result.append(JiraType(id=str(item.get("id", "")), name=kind, mode="live"))
        return result

    async def search(self, query: JiraSearchRequest, token: str | None = None) -> JiraPage:
        server_api = self.settings.jira_api_version == "2"
        payload: dict[str, Any] = {
            "jql": controlled_jql(
                query, epic_issue_type_id=self.settings.jira_epic_issue_type_id
            ),
            "maxResults": self.settings.jira_max_results_per_request,
            "fields": self.mapper.fields,
        }
        start_at = 0
        if server_api:
            if token is not None:
                if not token.isascii() or not token.isdecimal():
                    raise JiraResponseError()
                try:
                    start_at = int(token)
                except ValueError:
                    raise JiraResponseError() from None
            payload["startAt"] = start_at
        elif token is not None:
            payload["nextPageToken"] = token
        data = await self.request(
            "POST", "/search" if server_api else "/search/jql", payload=payload
        )
        if not isinstance(data, dict) or not isinstance(data.get("issues"), list):
            raise JiraResponseError()
        issues, rejected = [], 0
        for item in data["issues"]:
            try:
                issues.append(self.mapper.normalize(item))
            except JiraResponseError:
                rejected += 1
        if server_api:
            returned_start, total = data.get("startAt"), data.get("total")
            if (
                type(returned_start) is not int
                or returned_start != start_at
                or type(total) is not int
                or total < 0
            ):
                raise JiraResponseError()
            next_start = start_at + len(data["issues"])
            if next_start < total and not data["issues"]:
                raise JiraResponseError()
            next_token = str(next_start) if next_start < total else None
        else:
            next_token = data.get("nextPageToken")
            if next_token is not None and (
                not isinstance(next_token, str) or len(next_token) > 4096
            ):
                raise JiraResponseError()
        return JiraPage(issues=issues, next_page_token=next_token, rejected_items=rejected)

    async def issue(self, key: str) -> NormalizedJiraIssue:
        return self.mapper.normalize(
            await self.request(
                "GET",
                "/issue/" + quote(key, safe=""),
                params={"fields": ",".join(self.mapper.fields)},
            )
        )

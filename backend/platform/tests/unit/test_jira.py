import json

import httpx
import pytest

from app.core.config import Settings
from app.integrations.jira.client import JiraClient, controlled_jql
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
from app.integrations.jira.mock_client import MockJiraClient
from app.schemas.jira import JiraIssueType, JiraSearchRequest


def jira_settings(**overrides) -> Settings:
    return Settings(
        _env_file=None,
        jira_base_url="https://enterprise-jira.onefiserv.net",
        jira_service_account_username="test-account",
        jira_service_account_token="test-token",
        jira_max_retries=0,
        **overrides,
    )


@pytest.mark.parametrize(
    "status,error",
    [
        (400, JiraInvalidRequestError),
        (401, JiraAuthenticationError),
        (403, JiraAuthorizationError),
        (404, JiraResourceNotFoundError),
        (429, JiraRateLimitError),
        (500, JiraUnavailableError),
    ],
)
async def test_jira_errors_are_safely_translated(status: int, error: type[Exception]) -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(status, text="secret-canary upstream credentials")
        )
    ) as client:
        with pytest.raises(error) as captured:
            await JiraClient(jira_settings(), client).health()
    assert "canary" not in str(captured.value)


async def test_jira_enhanced_pagination_and_controlled_jql() -> None:
    tokens = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST" and request.url.path == "/rest/api/3/search/jql"
        assert request.headers["Authorization"].startswith("Basic ")
        body = json.loads(request.content)
        tokens.append(body.get("nextPageToken"))
        assert 'project = "DEMO"' in body["jql"]
        return httpx.Response(
            200,
            json={"issues": [], "nextPageToken": "second"} if len(tokens) == 1 else {"issues": []},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JiraClient(jira_settings(), client)
        first = await provider.search(JiraSearchRequest(project_key="DEMO"))
        second = await provider.search(JiraSearchRequest(project_key="DEMO"), first.next_page_token)
    assert tokens == [None, "second"] and second.next_page_token is None
    query = controlled_jql(JiraSearchRequest(project_key="DEMO", text='value" OR project = OTHER'))
    assert '\\"' in query


@pytest.mark.parametrize("api_version", ["2", "3"])
async def test_jira_bearer_authentication_uses_configured_token_and_base_url(
    api_version: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == (
            f"https://enterprise-jira.onefiserv.net/rest/api/{api_version}/myself"
        )
        assert request.headers["Authorization"] == "Bearer test-bearer-token"
        return httpx.Response(200, json={"accountId": "test-account"})

    settings = jira_settings(
        jira_api_version=api_version,
        jira_auth_type="bearer_token",
        jira_bearer_token="test-bearer-token",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await JiraClient(settings, client).health()


async def test_jira_bearer_authentication_requires_token() -> None:
    settings = jira_settings(jira_auth_type="bearer_token")
    transport = httpx.MockTransport(lambda _: httpx.Response(200))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(JiraConfigurationError):
            await JiraClient(settings, client).health()


async def test_server_projects_issue_types_and_issue_use_v2_response_shapes() -> None:
    responses = {
        "/rest/api/2/project": [
            {"id": "2", "key": "OTHER", "name": "Other project"},
            {"id": "1", "key": "DEMO", "name": "Demo project"},
        ],
        "/rest/api/2/project/DEMO": {
            "id": "1",
            "issueTypes": [
                {"id": "10000", "name": "Feature"},
                {"id": "11", "name": "Story"},
                {"id": "12", "name": "Bug"},
            ],
        },
        "/rest/api/2/issue/DEMO-1": {
            "id": "100",
            "key": "DEMO-1",
            "fields": {
                "project": {"key": "DEMO"},
                "issuetype": {"name": "Story"},
                "summary": "Account lookup",
                "description": "Server descriptions are plain text.",
            },
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        if request.url.path == "/rest/api/2/project/DEMO":
            assert request.url.params["expand"] == "issueTypes"
        return httpx.Response(200, json=responses[request.url.path])

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JiraClient(
            jira_settings(jira_api_version="2", jira_epic_issue_type_id="10000"), client
        )
        first, total = await provider.projects(1, 1)
        second, second_total = await provider.projects(2, 1)
        types = await provider.issue_types("DEMO")
        issue = await provider.issue("DEMO-1")
    assert total == second_total == 2
    assert [project.key for project in first + second] == ["DEMO", "OTHER"]
    assert {kind.name for kind in types} == {JiraIssueType.EPIC, JiraIssueType.STORY}
    assert issue.issue_type == JiraIssueType.STORY
    assert issue.description == "Server descriptions are plain text."
    assert issue.mode == "live"


async def test_server_search_advances_offset_including_rejected_items() -> None:
    offsets = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST" and request.url.path == "/rest/api/2/search"
        body = json.loads(request.content)
        assert "nextPageToken" not in body
        assert 'project = "DEMO"' in body["jql"]
        assert 'issuetype IN ("10000", "Story")' in body["jql"]
        offsets.append(body["startAt"])
        issue_type = (
            {"id": "10000", "name": "Feature"}
            if body["startAt"] == 0
            else {"id": "10001", "name": "Story"}
        )
        issues = [
            {
                "id": str(body["startAt"] + 1),
                "key": f"DEMO-{body['startAt'] + 1}",
                "fields": {
                    "project": {"key": "DEMO"},
                    "issuetype": issue_type,
                    "summary": "Reviewed workflow",
                },
            }
        ]
        if body["startAt"] == 0:
            issues.append({"id": "invalid"})
        return httpx.Response(
            200,
            json={"startAt": body["startAt"], "maxResults": 2, "total": 3, "issues": issues},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JiraClient(
            jira_settings(jira_api_version="2", jira_epic_issue_type_id="10000"), client
        )
        query = JiraSearchRequest(
            project_key="DEMO", issue_types=[JiraIssueType.EPIC, JiraIssueType.STORY]
        )
        first = await provider.search(query)
        second = await provider.search(query, first.next_page_token)
    assert offsets == [0, 2]
    assert first.rejected_items == 1 and second.rejected_items == 0
    assert first.next_page_token == "2" and second.next_page_token is None
    assert {issue.issue_type for issue in first.issues + second.issues} == {
        JiraIssueType.EPIC,
        JiraIssueType.STORY,
    }


@pytest.mark.parametrize(
    "pagination",
    [
        {"startAt": 1, "total": 1},
        {"startAt": 0, "total": -1},
        {"startAt": 0, "total": "0"},
        {"startAt": 0, "total": 1},
    ],
)
async def test_server_search_rejects_invalid_or_nonadvancing_pages(pagination: dict) -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={**pagination, "issues": []})
    )
    async with httpx.AsyncClient(transport=transport) as client:
        provider = JiraClient(jira_settings(jira_api_version="2"), client)
        with pytest.raises(JiraResponseError):
            await provider.search(JiraSearchRequest(project_key="DEMO"))


@pytest.mark.parametrize("token", ["-1", "cloud-cursor", ""])
async def test_server_search_rejects_invalid_offset_before_request(token: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        pytest.fail("An invalid offset must not be sent to Jira.")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JiraClient(jira_settings(jira_api_version="2"), client)
        with pytest.raises(JiraResponseError):
            await provider.search(JiraSearchRequest(project_key="DEMO"), token)


@pytest.mark.parametrize("configured_epic_id", ["", "10000", "10002"])
def test_renamed_epic_requires_an_explicit_matching_type_id(configured_epic_id: str) -> None:
    mapper = JiraFieldMapper(jira_settings(jira_epic_issue_type_id=configured_epic_id))
    item = {
        "id": "1",
        "key": "DEMO-1",
        "fields": {
            "project": {"key": "DEMO"},
            "issuetype": {"id": "10000", "name": "Feature"},
            "summary": "Account workflows",
        },
    }
    if configured_epic_id == "10000":
        assert mapper.normalize(item).issue_type == JiraIssueType.EPIC
    else:
        with pytest.raises(JiraResponseError):
            mapper.normalize(item)


def test_jira_field_mapping_adf_custom_fields_and_hierarchy() -> None:
    mapper = JiraFieldMapper(jira_settings(jira_acceptance_criteria_field="customfield_12345"))
    issue = mapper.normalize(
        {
            "id": "42",
            "key": "DEMO-1",
            "fields": {
                "project": {"key": "DEMO", "name": "Example project"},
                "issuetype": {"name": "Requirement"},
                "summary": "Lookup",
                "description": {
                    "type": "doc",
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": "Account details"}],
                        }
                    ],
                },
                "customfield_12345": "Only the requested account is returned.",
                "parent": {"key": "DEMO-2"},
                "labels": ["accounts"],
                "components": [{"name": "API"}],
            },
        }
    )
    assert issue.description == "Account details"
    assert issue.project_key == "DEMO"
    assert issue.issue_type == JiraIssueType.REQUIREMENT and issue.parent_key == "DEMO-2"
    assert issue.acceptance_criteria.startswith("Only")


async def test_mock_jira_is_explicit_and_covers_all_required_types() -> None:
    provider = MockJiraClient()
    health = await provider.health()
    assert health.mode == "mock" and not health.connected
    first = await provider.search(JiraSearchRequest(project_key="MOCK"))
    second = await provider.search(JiraSearchRequest(project_key="MOCK"), first.next_page_token)
    assert {issue.issue_type for issue in first.issues + second.issues} == set(JiraIssueType)

from app.integrations.jira.exceptions import JiraResourceNotFoundError
from app.integrations.llm.base import ProviderHealth
from app.schemas.jira import (
    JiraIssueType,
    JiraPage,
    JiraProject,
    JiraSearchRequest,
    JiraType,
    NormalizedJiraIssue,
)


class MockJiraClient:
    async def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider="jira",
            mode="mock",
            configured=True,
            connected=False,
            message="Mock Jira API linked; no external Jira connection.",
        )

    async def projects(self, page: int, page_size: int) -> tuple[list[JiraProject], int]:
        projects = [
            JiraProject(id="mock-project", key="MOCK", name="Mock Jira Project", mode="mock")
        ]
        start = (page - 1) * page_size
        return projects[start : start + page_size], len(projects)

    async def issue_types(self, project_key: str) -> list[JiraType]:
        if project_key != "MOCK":
            raise JiraResourceNotFoundError()
        return [
            JiraType(id=f"mock-{kind.value.lower()}", name=kind, mode="mock")
            for kind in JiraIssueType
        ]

    def issues(self) -> list[NormalizedJiraIssue]:
        return [
            NormalizedJiraIssue(
                external_id=f"mock-{index}",
                issue_key=f"MOCK-{index}",
                project_key="MOCK",
                issue_type=kind,
                summary=f"Mock {kind.value}: account lookup",
                description="Offline sample only. Retrieve the selected account details.",
                acceptance_criteria="Sample criterion requiring tester validation.",
                parent_key="MOCK-1" if index > 1 else None,
                child_keys=["MOCK-2", "MOCK-3", "MOCK-4"] if index == 1 else [],
                labels=["tip-mock"],
                components=["accounts"],
                module="accounts",
                mode="mock",
            )
            for index, kind in enumerate(JiraIssueType, 1)
        ]

    async def search(self, query: JiraSearchRequest, token: str | None = None) -> JiraPage:
        issues = [
            item
            for item in self.issues()
            if item.issue_type in query.issue_types
            and item.project_key == query.project_key
            and (
                not query.text
                or query.text.casefold() in (item.summary + item.description).casefold()
            )
        ]
        start = int(token or "0")
        return JiraPage(
            issues=issues[start : start + 2],
            next_page_token=str(start + 2) if start + 2 < len(issues) else None,
        )

    async def issue(self, key: str) -> NormalizedJiraIssue:
        for issue in self.issues():
            if issue.issue_key == key:
                return issue
        raise JiraResourceNotFoundError()

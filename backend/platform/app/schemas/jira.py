from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.common import PaginationParameters


class JiraIssueType(StrEnum):
    EPIC = "Epic"
    STORY = "Story"
    REQUIREMENT = "Requirement"
    TASK = "Task"


JiraProjectKey = Annotated[
    str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z][A-Z0-9_]{0,49}$")
]


class JiraSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_key: JiraProjectKey
    issue_types: list[JiraIssueType] = Field(
        default_factory=lambda: list(JiraIssueType), min_length=1, max_length=4
    )
    text: str | None = Field(default=None, max_length=200)
    updated_since: AwareDatetime | None = None


class JiraProject(BaseModel):
    id: str
    key: str
    name: str
    mode: Literal["mock", "live"]


class JiraType(BaseModel):
    id: str
    name: JiraIssueType
    mode: Literal["mock", "live"]


class JiraLink(BaseModel):
    issue_key: str
    relationship: str
    direction: Literal["inward", "outward"]


class NormalizedJiraIssue(BaseModel):
    external_id: str = Field(max_length=100)
    issue_key: str = Field(pattern=r"^[A-Z][A-Z0-9_]*-[0-9]+$", max_length=100)
    project_key: str = Field(max_length=50)
    issue_type: JiraIssueType
    summary: str = Field(max_length=1000)
    description: str = Field(default="", max_length=30000)
    acceptance_criteria: str = Field(default="", max_length=30000)
    requirement_type: str = Field(default="", max_length=500)
    business_priority: str = Field(default="", max_length=100)
    module: str = Field(default="", max_length=500)
    external_test_references: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    components: list[str] = Field(default_factory=list)
    links: list[JiraLink] = Field(default_factory=list)
    parent_key: str | None = None
    child_keys: list[str] = Field(default_factory=list)
    mode: Literal["mock", "live"]
    redacted: bool = False


class JiraPage(BaseModel):
    issues: list[NormalizedJiraIssue]
    next_page_token: str | None = None
    rejected_items: int = 0


class JiraItemRead(NormalizedJiraIssue):
    id: UUID
    project_id: UUID
    version: int
    last_synced_at: AwareDatetime


class JiraItemQuery(PaginationParameters):
    issue_type: JiraIssueType | None = None
    jira_project_key: str | None = Field(default=None, max_length=50)
    search: str | None = Field(default=None, max_length=200)
    sort_by: Literal["issue_key", "summary", "last_synced_at"] = "issue_key"
    sort_order: Literal["asc", "desc"] = "asc"


class JiraSyncRead(BaseModel):
    id: UUID
    project_id: UUID
    job_id: UUID
    status: str
    jira_project_key: str
    mode: str
    items_synced: int
    rejected_items: int
    error_code: str | None
    created_at: AwareDatetime

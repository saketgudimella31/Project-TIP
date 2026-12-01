from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.core.quality_types import AutomationStatus, TestCaseStatus
from app.core.requirement_types import Priority
from app.schemas.common import PaginationParameters


class TestStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    expected_result: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


class TestCaseContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
    objective: str = Field(default="", max_length=10000)
    preconditions: list[Annotated[str, StringConstraints(max_length=4000)]] = Field(
        default_factory=list, max_length=100
    )
    steps: list[TestStep] = Field(min_length=1, max_length=200)
    test_type: str = Field(default="FUNCTIONAL", min_length=1, max_length=50)
    priority: Priority = Priority.UNSPECIFIED
    automation_status: AutomationStatus = AutomationStatus.MANUAL
    source_system: Literal["MANUAL", "CSV", "EXCEL", "QTEST", "TOSCA", "JIRA"] = "MANUAL"
    external_id: str | None = Field(default=None, max_length=200)
    source_reference: str | None = Field(default=None, max_length=1000)
    jira_reference: str | None = Field(default=None, max_length=200)
    requirement_references: list[UUID] = Field(default_factory=list, max_length=100)
    module: str | None = Field(default=None, max_length=200)
    status: TestCaseStatus = TestCaseStatus.ACTIVE


class TestCaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    content: TestCaseContent


class TestCaseRead(TestCaseContent):
    id: UUID
    project_id: UUID
    version: int
    created_at: AwareDatetime
    updated_at: AwareDatetime


class TestCaseQuery(PaginationParameters):
    status: TestCaseStatus | None = None
    priority: Priority | None = None
    automation_status: AutomationStatus | None = None
    source_system: str | None = Field(default=None, max_length=32)
    module: str | None = Field(default=None, max_length=200)
    search: str | None = Field(default=None, max_length=200)
    sort_by: Literal["created_at", "updated_at", "title"] = "created_at"
    sort_order: Literal["asc", "desc"] = "desc"


class ImportIssue(BaseModel):
    row: int
    code: str
    message: str


class TestCaseImport(BaseModel):
    records: list[TestCaseContent]
    issues: list[ImportIssue]


class ImportReport(BaseModel):
    id: UUID
    project_id: UUID
    created: int
    duplicates: int
    rejected: int
    issues: list[ImportIssue]
    created_at: AwareDatetime

from typing import Any, Literal

from pydantic import ValidationError

from app.core.config import Settings
from app.integrations.jira.exceptions import JiraResponseError
from app.schemas.jira import JiraIssueType, JiraLink, NormalizedJiraIssue
from app.services.file_security import PatternSecretRedactor


def plain_text(value: object, depth: int = 0) -> str:
    if depth > 25:
        raise JiraResponseError()
    if isinstance(value, str):
        return value[:30000]
    if isinstance(value, list):
        return "\n".join(plain_text(item, depth + 1) for item in value[:1000])[:30000]
    if isinstance(value, dict):
        if value.get("type") == "hardBreak":
            return "\n"
        if isinstance(value.get("text"), str):
            return str(value["text"])
        if isinstance(value.get("content"), list):
            separator = "" if value.get("type") in {"paragraph", "heading"} else "\n"
            return separator.join(plain_text(item, depth + 1) for item in value["content"][:1000])[
                :30000
            ]
        for key in ("name", "value", "key"):
            if isinstance(value.get(key), str):
                return str(value[key])
    return ""


class JiraFieldMapper:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def fields(self) -> list[str]:
        return list(
            dict.fromkeys(
                value
                for value in [
                    self.settings.jira_summary_field,
                    self.settings.jira_description_field,
                    self.settings.jira_acceptance_criteria_field,
                    self.settings.jira_requirement_type_field,
                    self.settings.jira_external_test_case_field,
                    self.settings.jira_business_priority_field,
                    self.settings.jira_component_field,
                    "project",
                    "issuetype",
                    "parent",
                    "subtasks",
                    "labels",
                    "components",
                    "issuelinks",
                    "priority",
                ]
                if value
            )
        )

    def issue_type(self, value: object) -> JiraIssueType | None:
        if (
            self.settings.jira_epic_issue_type_id
            and isinstance(value, dict)
            and str(value.get("id", "")) == self.settings.jira_epic_issue_type_id
        ):
            return JiraIssueType.EPIC
        name = plain_text(value)
        return next(
            (kind for kind in JiraIssueType if kind.value.casefold() == name.casefold()),
            None,
        )

    def normalize(
        self, value: object, mode: Literal["mock", "live"] = "live"
    ) -> NormalizedJiraIssue:
        try:
            if not isinstance(value, dict) or not isinstance(value.get("fields"), dict):
                raise JiraResponseError()
            fields: dict[str, Any] = value["fields"]
            project = fields.get("project")
            if not isinstance(project, dict) or not isinstance(project.get("key"), str):
                raise JiraResponseError()
            issue_type = self.issue_type(fields.get("issuetype"))
            if issue_type is None:
                raise JiraResponseError()
            redactor = PatternSecretRedactor()
            redacted = False

            def safe(field: str) -> str:
                nonlocal redacted
                result = redactor.redact(plain_text(fields.get(field)))
                redacted = redacted or bool(result.count)
                return result.text

            links = []
            for link in fields.get("issuelinks", [])[:1000]:
                if not isinstance(link, dict):
                    continue
                for direction, key in (("inward", "inwardIssue"), ("outward", "outwardIssue")):
                    target = link.get(key)
                    if isinstance(target, dict) and isinstance(target.get("key"), str):
                        links.append(
                            JiraLink.model_validate(
                                {
                                    "issue_key": target["key"],
                                    "relationship": plain_text(link.get("type")),
                                    "direction": direction,
                                }
                            )
                        )
            components = [plain_text(item) for item in fields.get("components", [])[:100]]
            external = safe(self.settings.jira_external_test_case_field)
            return NormalizedJiraIssue(
                external_id=str(value["id"]),
                issue_key=str(value["key"]),
                project_key=project["key"],
                issue_type=issue_type,
                summary=safe(self.settings.jira_summary_field),
                description=safe(self.settings.jira_description_field),
                acceptance_criteria=safe(self.settings.jira_acceptance_criteria_field),
                requirement_type=safe(self.settings.jira_requirement_type_field),
                business_priority=safe(self.settings.jira_business_priority_field or "priority"),
                module=safe(self.settings.jira_component_field)
                if self.settings.jira_component_field
                else ", ".join(components),
                external_test_references=external.splitlines() if external else [],
                labels=[str(item)[:200] for item in fields.get("labels", [])[:100]],
                components=components,
                links=links,
                parent_key=plain_text(fields.get("parent")) or None,
                child_keys=[plain_text(item) for item in fields.get("subtasks", [])[:1000]],
                mode=mode,
                redacted=redacted,
            )
        except (KeyError, TypeError, ValueError, ValidationError):
            raise JiraResponseError() from None

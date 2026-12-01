from app.core.constants import ErrorCategory
from app.core.exceptions import DomainError


class JiraConfigurationError(DomainError):
    code = "JIRA_NOT_CONFIGURED"
    message = "Configure Jira and its selected authentication method before enabling live access."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class JiraAuthenticationError(DomainError):
    code = "JIRA_AUTHENTICATION_FAILED"
    message = "Unable to authenticate with Jira."
    status_code = 502
    category = ErrorCategory.AUTHORIZATION


class JiraAuthorizationError(JiraAuthenticationError):
    code = "JIRA_PERMISSION_DENIED"
    message = "The Jira service account cannot access this resource."


class JiraRateLimitError(DomainError):
    code = "JIRA_RATE_LIMITED"
    message = "Jira request limits were reached. Retry later."
    status_code = 429
    category = ErrorCategory.TEMPORARY_EXTERNAL


class JiraUnavailableError(DomainError):
    code = "JIRA_UNAVAILABLE"
    message = "Jira is temporarily unavailable."
    status_code = 503
    category = ErrorCategory.TEMPORARY_EXTERNAL


class JiraInvalidRequestError(DomainError):
    code = "JIRA_INVALID_REQUEST"
    message = "Jira rejected the controlled search or requested fields."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class JiraResourceNotFoundError(DomainError):
    code = "JIRA_RESOURCE_NOT_FOUND"
    message = "The requested Jira resource is unavailable."
    status_code = 404
    category = ErrorCategory.PERMANENT_EXTERNAL


class JiraResponseError(DomainError):
    code = "JIRA_INVALID_RESPONSE"
    message = "Jira returned data that could not be safely normalized."
    status_code = 502
    category = ErrorCategory.PERMANENT_EXTERNAL

from app.core.constants import ErrorCategory
from app.core.exceptions import DomainError


class EntityNotFoundError(DomainError):
    code = "RESOURCE_NOT_FOUND"
    message = "The requested resource was not found in this project."
    status_code = 404
    category = ErrorCategory.USER_CORRECTABLE


class InvalidEvidenceError(DomainError):
    code = "INVALID_EVIDENCE"
    message = "Select valid evidence from completed analysis in this project."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class RequirementVersionConflictError(DomainError):
    code = "REQUIREMENT_VERSION_CONFLICT"
    message = "The requirement changed. Refresh it before applying this action."
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE


class InvalidReviewTransitionError(DomainError):
    code = "INVALID_REVIEW_TRANSITION"
    message = "This review action is not permitted for the current status."
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE


class LLMConfigurationError(DomainError):
    code = "LLM_NOT_CONFIGURED"
    message = "Configure the internal model provider before using live AI."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class LLMResponseValidationError(DomainError):
    code = "LLM_RESPONSE_INVALID"
    message = "The model did not return valid, evidence-linked structured output."
    status_code = 502
    category = ErrorCategory.PERMANENT_EXTERNAL


class LLMUnavailableError(DomainError):
    code = "LLM_UNAVAILABLE"
    message = "The configured model service is temporarily unavailable."
    status_code = 503
    category = ErrorCategory.TEMPORARY_EXTERNAL


class InputLimitError(DomainError):
    code = "OPERATION_LIMIT_EXCEEDED"
    message = "The selection exceeds this operation's configured processing limit."
    status_code = 413
    category = ErrorCategory.USER_CORRECTABLE


class FeatureDeferredError(DomainError):
    code = "FEATURE_NOT_ENABLED"
    message = "This optional capability is not enabled in the current configuration."
    status_code = 501
    category = ErrorCategory.CONFIGURATION

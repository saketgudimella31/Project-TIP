from app.core.constants import ErrorCategory


class DomainError(Exception):
    code = "INTERNAL_ERROR"
    message = "An unexpected error occurred."
    status_code = 500
    category = ErrorCategory.INTERNAL

    def __init__(self) -> None:
        super().__init__(self.message)


class DatabaseConfigurationError(DomainError):
    code = "DATABASE_NOT_CONFIGURED"
    message = "The database connection is not configured."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class DatabaseUnavailableError(DomainError):
    code = "DATABASE_UNAVAILABLE"
    message = "The database is temporarily unavailable."
    status_code = 503
    category = ErrorCategory.TEMPORARY_EXTERNAL


class DatabaseSchemaNotReadyError(DomainError):
    code = "DATABASE_SCHEMA_NOT_READY"
    message = "The database schema is not ready. Apply the required migrations."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class AuthenticationConfigurationError(DomainError):
    code = "AUTHENTICATION_NOT_CONFIGURED"
    message = "An enterprise authentication provider must be configured."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class AuthenticationRequiredError(DomainError):
    code = "AUTHENTICATION_REQUIRED"
    message = "Authentication is required."
    status_code = 401
    category = ErrorCategory.AUTHORIZATION


class PermissionDeniedError(DomainError):
    code = "PERMISSION_DENIED"
    message = "You do not have permission to perform this operation."
    status_code = 403
    category = ErrorCategory.AUTHORIZATION


class InvalidRequestError(DomainError):
    code = "INVALID_REQUEST"
    message = "The request could not be processed."
    status_code = 400
    category = ErrorCategory.USER_CORRECTABLE


class UploadTooLargeError(DomainError):
    code = "UPLOAD_TOO_LARGE"
    message = "The request exceeds the configured size limit."
    status_code = 413
    category = ErrorCategory.USER_CORRECTABLE


class ProjectNotFoundError(DomainError):
    code = "PROJECT_NOT_FOUND"
    message = "The project was not found or is archived."
    status_code = 404
    category = ErrorCategory.USER_CORRECTABLE


class ProjectVersionConflictError(DomainError):
    code = "PROJECT_VERSION_CONFLICT"
    message = "The project has changed. Reload it and retry with its current version."
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE

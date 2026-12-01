from app.core.constants import ErrorCategory
from app.core.exceptions import DomainError


class SourceNotFoundError(DomainError):
    code = "SOURCE_NOT_FOUND"
    message = "The source was not found in this project."
    status_code = 404
    category = ErrorCategory.USER_CORRECTABLE


class SourceConflictError(DomainError):
    code = "SOURCE_CONFLICT"
    message = "The upload has changed or this request conflicts with previously received content."
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE


class UploadIncompleteError(SourceConflictError):
    code = "UPLOAD_INCOMPLETE"
    message = "All declared file chunks must be received before completing the upload."


class UnsafePathError(DomainError):
    code = "UNSAFE_FILE_PATH"
    message = "A file path is unsafe or exceeds the supported path limits."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class UnsupportedFileTypeError(DomainError):
    code = "UNSUPPORTED_FILE_TYPE"
    message = "This file type is not supported for source ingestion."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class FileTooLargeError(UnsupportedFileTypeError):
    code = "FILE_TOO_LARGE"
    message = "The file exceeds the configured file-size limit."
    status_code = 413


class BinaryFileError(UnsupportedFileTypeError):
    code = "BINARY_FILE_REJECTED"
    message = "Binary content is not supported for source ingestion."


class UnsupportedEncodingError(UnsupportedFileTypeError):
    code = "UNSUPPORTED_TEXT_ENCODING"
    message = "Use UTF-8 text, or UTF-16 text with a byte-order mark."


class UnsafeArchiveError(DomainError):
    code = "UNSAFE_ARCHIVE"
    message = "The ZIP is invalid, unsafe, or exceeds the configured archive limits."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class UploadExpiredError(SourceConflictError):
    code = "UPLOAD_EXPIRED"
    message = "The upload session has expired. Start a new upload."


class JobNotFoundError(DomainError):
    code = "JOB_NOT_FOUND"
    message = "The background job was not found."
    status_code = 404
    category = ErrorCategory.USER_CORRECTABLE


class JobConflictError(SourceConflictError):
    code = "JOB_STATE_CONFLICT"
    message = "The job has already finished and cannot be cancelled."


class RepositoryAccessError(DomainError):
    code = "REPOSITORY_ACCESS_FAILED"
    message = "The repository or reference is unavailable or cannot be accessed."
    status_code = 502
    category = ErrorCategory.PERMANENT_EXTERNAL


class RepositoryRateLimitError(RepositoryAccessError):
    code = "REPOSITORY_RATE_LIMITED"
    message = "The repository provider rate limit was reached. Retry later."
    status_code = 429
    category = ErrorCategory.TEMPORARY_EXTERNAL


class RepositoryConfigurationError(RepositoryAccessError):
    code = "REPOSITORY_NOT_CONFIGURED"
    message = "Enable and configure this repository provider before using it."
    status_code = 503
    category = ErrorCategory.CONFIGURATION


class InvalidRepositoryURLError(DomainError):
    code = "INVALID_REPOSITORY_URL"
    message = (
        "Use an HTTPS repository URL on the configured provider "
        "without credentials or query parameters."
    )
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE

from app.core.constants import ErrorCategory
from app.core.exceptions import DomainError


class TestCaseVersionConflictError(DomainError):
    code = "TEST_CASE_VERSION_CONFLICT"
    message = (
        "The test case changed or its external reference already exists. Refresh before retrying."
    )
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE


class InvalidTraceabilityTransitionError(DomainError):
    code = "INVALID_TRACEABILITY_TRANSITION"
    message = "Use current approved requirements and active test cases for this mapping decision."
    status_code = 409
    category = ErrorCategory.USER_CORRECTABLE


class TestCaseImportError(DomainError):
    code = "TEST_CASE_IMPORT_INVALID"
    message = "No valid test cases were imported. Inspect the row-level import report."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE


class CoverageNotCalculableError(DomainError):
    code = "COVERAGE_NOT_CALCULABLE"
    message = "Coverage requires at least one approved requirement."
    status_code = 422
    category = ErrorCategory.USER_CORRECTABLE

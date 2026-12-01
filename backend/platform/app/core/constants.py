from enum import StrEnum


class Environment(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Role(StrEnum):
    ADMIN = "ADMIN"
    ANALYST = "ANALYST"
    TESTER = "TESTER"
    VIEWER = "VIEWER"


class ErrorCategory(StrEnum):
    USER_CORRECTABLE = "user_correctable"
    CONFIGURATION = "configuration_related"
    AUTHORIZATION = "authorization_related"
    TEMPORARY_EXTERNAL = "temporary_external_failure"
    PERMANENT_EXTERNAL = "permanent_external_failure"
    INTERNAL = "internal_unexpected_failure"

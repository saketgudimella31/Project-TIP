from enum import StrEnum


class RequirementStatus(StrEnum):
    GENERATED = "GENERATED"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EDITED = "EDITED"
    MERGED = "MERGED"
    DUPLICATE = "DUPLICATE"
    REQUIRES_REGENERATION = "REQUIRES_REGENERATION"


class ReviewAction(StrEnum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    SUBMIT = "SUBMIT"
    DUPLICATE = "DUPLICATE"
    MERGE = "MERGE"
    REGENERATE = "REGENERATE"


class Priority(StrEnum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNSPECIFIED = "UNSPECIFIED"


class GenerationMethod(StrEnum):
    AI = "AI"
    MOCK = "MOCK"
    MANUAL = "MANUAL"
    ARTIFACT = "ARTIFACT"

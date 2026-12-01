from enum import StrEnum


class TestCaseStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DRAFT = "DRAFT"
    RETIRED = "RETIRED"


class AutomationStatus(StrEnum):
    MANUAL = "MANUAL"
    AUTOMATED = "AUTOMATED"
    PLANNED = "PLANNED"


class MappingStatus(StrEnum):
    SUGGESTED = "SUGGESTED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL = "MANUAL"
    STALE = "STALE"

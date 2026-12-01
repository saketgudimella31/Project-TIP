from enum import StrEnum


class SourceKind(StrEnum):
    FILES = "FILES"
    CHUNKS = "CHUNKS"
    ZIP = "ZIP"
    GITHUB = "GITHUB"
    GITLAB = "GITLAB"


class SourceStatus(StrEnum):
    UPLOADING = "UPLOADING"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    PARTIALLY_COMPLETED = "PARTIALLY_COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class JobStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    PARTIALLY_SUCCEEDED = "PARTIALLY_SUCCEEDED"
    CANCELLED = "CANCELLED"


class RedactionStatus(StrEnum):
    NOT_DETECTED = "NOT_DETECTED"
    REDACTED = "REDACTED"


class InventoryKind(StrEnum):
    FILE = "FILE"
    DIRECTORY = "DIRECTORY"

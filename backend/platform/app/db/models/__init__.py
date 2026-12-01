"""Explicit model registration for Alembic metadata discovery."""

from app.db.base import Base
from app.db.models.analysis import AIGenerationRun, AnalysisRun, SourceChunk
from app.db.models.assistance import GapSuggestion, TrainingDatasetRecord
from app.db.models.audit_event import AuditEvent
from app.db.models.background_job import BackgroundJob
from app.db.models.comparison import RequirementMatch
from app.db.models.jira import JiraItem, JiraSyncRun
from app.db.models.project import Project
from app.db.models.reporting import CoverageRun, ExportRecord
from app.db.models.requirement import (
    Requirement,
    RequirementEvidence,
    RequirementReview,
    RequirementVersion,
)
from app.db.models.source import SourceConnection, SourceFile, SourceInventoryItem, UploadPart
from app.db.models.test_case import TestCase, TestCaseImportRun, TestCaseStep
from app.db.models.traceability import TraceabilityLink
from app.db.models.user import User

__all__ = [
    "AIGenerationRun",
    "AnalysisRun",
    "AuditEvent",
    "BackgroundJob",
    "Base",
    "GapSuggestion",
    "TrainingDatasetRecord",
    "JiraItem",
    "JiraSyncRun",
    "Project",
    "Requirement",
    "RequirementMatch",
    "RequirementEvidence",
    "RequirementReview",
    "RequirementVersion",
    "SourceChunk",
    "SourceConnection",
    "SourceFile",
    "SourceInventoryItem",
    "UploadPart",
    "User",
    "CoverageRun",
    "ExportRecord",
    "TestCase",
    "TestCaseImportRun",
    "TestCaseStep",
    "TraceabilityLink",
]

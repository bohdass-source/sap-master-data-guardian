"""Import all models so that metadata is complete for Alembic."""

from app.models.base import Base
from app.models.datasets import (
    Dataset,
    DatasetAccess,
    DatasetSnapshot,
    ImportFile,
    ImportJob,
    SourceRecord,
)
from app.models.identity import User, UserSession
from app.models.master_data import ENTITY_MODELS
from app.models.operations import AIGeneration, AuditEvent, MappingProfile, Report
from app.models.quality import (
    AssessmentRun,
    CorrectionProposal,
    DuplicateCandidate,
    IssueComment,
    MigrationProfile,
    QualityIssue,
    QualityRule,
    ReviewDecision,
    RuleVersion,
)

__all__ = [
    "ENTITY_MODELS",
    "AIGeneration",
    "AssessmentRun",
    "AuditEvent",
    "Base",
    "CorrectionProposal",
    "Dataset",
    "DatasetAccess",
    "DatasetSnapshot",
    "DuplicateCandidate",
    "ImportFile",
    "ImportJob",
    "IssueComment",
    "MappingProfile",
    "MigrationProfile",
    "QualityIssue",
    "QualityRule",
    "Report",
    "ReviewDecision",
    "RuleVersion",
    "SourceRecord",
    "User",
    "UserSession",
]

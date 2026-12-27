"""Enumerations shared by the domain, the database and the API."""

from enum import StrEnum


class EntityType(StrEnum):
    """Importable entity groups. Order is the parent-before-child load order."""

    BUSINESS_PARTNER = "business_partners"
    CONTRACT_ACCOUNT = "contract_accounts"
    CONNECTION_OBJECT = "connection_objects"
    PREMISE = "premises"
    INSTALLATION = "installations"
    CONTRACT = "contracts"
    DEVICE_LOCATION = "device_locations"
    DEVICE = "devices"
    POINT_OF_DELIVERY = "points_of_delivery"
    MARKET_LOCATION = "market_locations"
    METERING_LOCATION = "metering_locations"
    LOCATION_ASSIGNMENT = "location_assignments"
    POD_ASSIGNMENT = "pod_assignments"


class Division(StrEnum):
    STROM = "STROM"
    GAS = "GAS"


class PartnerType(StrEnum):
    PERSON = "PERSON"
    ORGANIZATION = "ORGANIZATION"


class MarketObjectType(StrEnum):
    MALO = "MALO"
    MELO = "MELO"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class RuleCategory(StrEnum):
    COMPLETENESS = "completeness"
    UNIQUENESS = "uniqueness"
    VALIDITY = "validity"
    CONSISTENCY = "consistency"
    REFERENTIAL_INTEGRITY = "referential_integrity"
    TIMELINESS = "timeliness"
    MIGRATION_READINESS = "migration_readiness"


class Role(StrEnum):
    ADMIN = "admin"
    SAP_CONSULTANT = "sap_consultant"
    DATA_STEWARD = "data_steward"
    REVIEWER = "reviewer"
    AUDITOR = "auditor"
    EMPLOYEE = "employee"


class ImportStatus(StrEnum):
    STAGED = "staged"  # parsed and validated, waiting for a decision
    INVALID = "invalid"  # file-level errors, cannot be committed as it stands
    COMMITTED = "committed"
    DISCARDED = "discarded"


class ImportSource(StrEnum):
    UPLOAD = "upload"
    SYNTHETIC = "synthetic"
    MOCK_SAP = "mock_sap"
    S4HANA = "s4hana"


class RowStatus(StrEnum):
    VALID = "valid"
    REJECTED = "rejected"


class SnapshotKind(StrEnum):
    IMPORT = "import"
    CORRECTED = "corrected"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class IssueStatus(StrEnum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    APPROVED = "approved"  # approved for correction
    RESOLVED = "resolved"
    REJECTED = "rejected"  # proposed correction rejected, the defect remains
    FALSE_POSITIVE = "false_positive"  # not a defect
    WAIVED = "waived"  # defect accepted for this scope


class DuplicateStatus(StrEnum):
    NEW = "new"
    IN_REVIEW = "in_review"
    CONFIRMED = "confirmed_duplicate"
    NOT_DUPLICATE = "not_duplicate"
    RESOLVED = "resolved"


class MatchMethod(StrEnum):
    EXACT = "exact"
    NORMALIZED = "normalized"
    FUZZY = "fuzzy"
    SEMANTIC = "semantic"


class ProposalStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    APPLIED = "applied"


class ReadinessStatus(StrEnum):
    NOT_ASSESSED = "not_assessed"
    IN_PROGRESS = "assessment_in_progress"
    REQUIRES_REMEDIATION = "requires_remediation"
    READY_FOR_TECHNICAL_REVIEW = "ready_for_technical_review"


class MappingStatus(StrEnum):
    UNMAPPED = "unmapped"
    MAPPED = "mapped"
    VALIDATED = "validated"
    REQUIRES_REVIEW = "requires_sap_consultant_review"


class ReportType(StrEnum):
    DATA_QUALITY = "data_quality_report"
    ISSUES = "issues_report"
    MAPPING = "mapping_report"
    DATA_EXPORT = "data_export"


class ReportFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"
    JSON = "json"
    HTML = "html"


class AIProvider(StrEnum):
    OFFLINE = "offline"
    OLLAMA = "ollama"
    OPENAI = "openai"

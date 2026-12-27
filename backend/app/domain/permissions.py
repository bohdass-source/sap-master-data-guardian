"""Role model. The API enforces these permissions; the UI only mirrors them."""

from enum import StrEnum

from app.domain.enums import Role


class Permission(StrEnum):
    DATASET_READ = "dataset:read"
    DATASET_IMPORT = "dataset:import"
    DATASET_DELETE = "dataset:delete"
    PII_READ = "pii:read"  # see personal data unmasked
    DATASET_READ_ALL = "dataset:read_all"  # organisation-wide visibility
    ASSESSMENT_RUN = "assessment:run"
    ISSUE_EDIT = "issue:edit"  # assign, comment, start review
    ISSUE_DECIDE = "issue:decide"  # approve, reject, waive, false positive
    CORRECTION_PROPOSE = "correction:propose"
    CORRECTION_APPLY = "correction:apply"  # build a corrected snapshot from approved proposals
    DUPLICATE_REVIEW = "duplicate:review"
    PROFILE_EDIT = "profile:edit"
    MAPPING_EDIT = "mapping:edit"
    RULE_EDIT = "rule:edit"
    REPORT_READ = "report:read"
    REPORT_GENERATE = "report:generate"
    AI_USE = "ai:use"
    AUDIT_READ = "audit:read"
    USER_MANAGE = "user:manage"


P = Permission

ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.ADMIN: frozenset(Permission),
    # Leads the project and may do everything. Four eyes still apply: nobody decides on an own proposal.
    Role.SAP_CONSULTANT: frozenset(Permission),
    Role.DATA_STEWARD: frozenset(
        {
            P.PII_READ,
            P.DATASET_READ,
            P.DATASET_IMPORT,
            P.ISSUE_EDIT,
            P.CORRECTION_PROPOSE,
            P.CORRECTION_APPLY,
            P.DUPLICATE_REVIEW,
            P.REPORT_READ,
            P.REPORT_GENERATE,
            P.AI_USE,
        }
    ),
    Role.REVIEWER: frozenset(
        {
            P.PII_READ,
            P.DATASET_READ,
            P.ISSUE_EDIT,
            P.ISSUE_DECIDE,
            P.DUPLICATE_REVIEW,
            P.REPORT_READ,
            P.REPORT_GENERATE,
            P.AI_USE,
        }
    ),
    Role.AUDITOR: frozenset({P.DATASET_READ, P.DATASET_READ_ALL, P.REPORT_READ, P.AUDIT_READ}),
    # General viewing: shared data sets only, personal data masked.
    Role.EMPLOYEE: frozenset({P.DATASET_READ, P.REPORT_READ}),
}


def has_permission(role: Role, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS[role]


def roles_with(permission: Permission) -> frozenset[Role]:
    return frozenset(role for role in Role if has_permission(role, permission))

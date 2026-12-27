from app.domain.enums import Role
from app.domain.permissions import ROLE_PERMISSIONS, Permission, has_permission

P = Permission
LEADS = {Role.ADMIN, Role.SAP_CONSULTANT}


def _roles_with(permission: Permission) -> set[Role]:
    return {role for role in Role if has_permission(role, permission)}


def test_every_role_is_defined_and_can_read() -> None:
    assert set(ROLE_PERMISSIONS) == set(Role)
    assert _roles_with(P.DATASET_READ) == set(Role)


def test_admins_and_consultants_have_every_permission() -> None:
    assert ROLE_PERMISSIONS[Role.ADMIN] == ROLE_PERMISSIONS[Role.SAP_CONSULTANT] == set(Permission)


def test_employees_only_view_what_is_shared() -> None:
    assert ROLE_PERMISSIONS[Role.EMPLOYEE] == {P.DATASET_READ, P.REPORT_READ}


def test_auditor_can_only_read() -> None:
    assert ROLE_PERMISSIONS[Role.AUDITOR] == {
        P.DATASET_READ,
        P.DATASET_READ_ALL,
        P.REPORT_READ,
        P.AUDIT_READ,
    }


def test_proposing_and_deciding_are_separate_roles() -> None:
    assert _roles_with(P.CORRECTION_PROPOSE) == LEADS | {Role.DATA_STEWARD}
    assert _roles_with(P.CORRECTION_APPLY) == LEADS | {Role.DATA_STEWARD}
    assert _roles_with(P.ISSUE_DECIDE) == LEADS | {Role.REVIEWER}


def test_sensitive_permissions() -> None:
    assert _roles_with(P.PII_READ) == LEADS | {Role.DATA_STEWARD, Role.REVIEWER}
    assert _roles_with(P.DATASET_READ_ALL) == LEADS | {Role.AUDITOR}
    assert _roles_with(P.AUDIT_READ) == LEADS | {Role.AUDITOR}
    assert _roles_with(P.USER_MANAGE) == LEADS
    assert _roles_with(P.RULE_EDIT) == LEADS
    assert _roles_with(P.DATASET_DELETE) == LEADS

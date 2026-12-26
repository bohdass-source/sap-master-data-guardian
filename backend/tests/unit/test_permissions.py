from app.domain.enums import Role
from app.domain.permissions import ROLE_PERMISSIONS, Permission, has_permission

P = Permission


def _roles_with(permission: Permission) -> set[Role]:
    return {role for role in Role if has_permission(role, permission)}


def test_every_role_is_defined_and_can_read() -> None:
    assert set(ROLE_PERMISSIONS) == set(Role)
    assert _roles_with(P.DATASET_READ) == set(Role)


def test_admin_has_every_permission() -> None:
    assert ROLE_PERMISSIONS[Role.ADMIN] == set(Permission)


def test_auditor_can_only_read() -> None:
    assert ROLE_PERMISSIONS[Role.AUDITOR] == {
        P.DATASET_READ,
        P.DATASET_READ_ALL,
        P.REPORT_READ,
        P.AUDIT_READ,
    }


def test_proposing_and_deciding_are_separate_roles() -> None:
    assert _roles_with(P.CORRECTION_PROPOSE) == {Role.ADMIN, Role.DATA_STEWARD}
    assert _roles_with(P.CORRECTION_APPLY) == {Role.ADMIN, Role.DATA_STEWARD}
    assert _roles_with(P.ISSUE_DECIDE) == {Role.ADMIN, Role.REVIEWER}


def test_sensitive_permissions() -> None:
    assert _roles_with(P.PII_READ) == {Role.ADMIN, Role.DATA_STEWARD, Role.REVIEWER}
    assert _roles_with(P.DATASET_READ_ALL) == {Role.ADMIN, Role.AUDITOR}
    assert _roles_with(P.AUDIT_READ) == {Role.ADMIN, Role.AUDITOR}
    assert _roles_with(P.USER_MANAGE) == {Role.ADMIN}
    assert _roles_with(P.RULE_EDIT) == {Role.ADMIN}
    assert _roles_with(P.DATASET_DELETE) == {Role.ADMIN}

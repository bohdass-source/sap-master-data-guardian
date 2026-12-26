from app.domain.enums import DuplicateStatus, IssueStatus, Role
from app.domain.permissions import ROLE_PERMISSIONS
from app.domain.workflow import (
    DUPLICATE_TRANSITIONS,
    ISSUE_COMMENT_REQUIRED,
    ISSUE_TRANSITIONS,
    allowed_duplicate_targets,
    allowed_issue_targets,
)

I_ = IssueStatus


def _reachable(start: str, edges: set[tuple[str, str]]) -> set[str]:
    seen, todo = {start}, [start]
    while todo:
        current = todo.pop()
        for source, target in edges:
            if source == current and target not in seen:
                seen.add(target)
                todo.append(target)
    return seen


def test_every_status_is_reachable() -> None:
    assert _reachable(I_.OPEN, set(ISSUE_TRANSITIONS)) == set(IssueStatus)
    assert _reachable(DuplicateStatus.NEW, set(DUPLICATE_TRANSITIONS)) == set(DuplicateStatus)


def test_no_decision_without_a_review() -> None:
    assert {target for source, target in ISSUE_TRANSITIONS if source is I_.OPEN} == {I_.IN_REVIEW}
    for decided in (I_.APPROVED, I_.REJECTED, I_.FALSE_POSITIVE, I_.WAIVED):
        assert {s for s, target in ISSUE_TRANSITIONS if target is decided} == {I_.IN_REVIEW}


def test_only_approved_issues_can_be_resolved_and_resolved_is_final() -> None:
    assert {s for s, target in ISSUE_TRANSITIONS if target is I_.RESOLVED} == {I_.APPROVED}
    assert not any(source is I_.RESOLVED for source, _ in ISSUE_TRANSITIONS)
    assert allowed_duplicate_targets(DuplicateStatus.RESOLVED) == []


def test_offered_targets_depend_on_the_role() -> None:
    def targets(role: Role, status: IssueStatus) -> set[IssueStatus]:
        return set(allowed_issue_targets(status, ROLE_PERMISSIONS[role]))

    assert targets(Role.REVIEWER, I_.IN_REVIEW) == {
        I_.APPROVED,
        I_.REJECTED,
        I_.FALSE_POSITIVE,
        I_.WAIVED,
    }
    assert targets(Role.DATA_STEWARD, I_.IN_REVIEW) == set()
    assert targets(Role.DATA_STEWARD, I_.APPROVED) == {I_.RESOLVED}
    assert targets(Role.SAP_CONSULTANT, I_.OPEN) == {I_.IN_REVIEW}
    assert all(targets(Role.AUDITOR, status) == set() for status in IssueStatus)


def test_negative_decisions_need_a_comment() -> None:
    assert {I_.REJECTED, I_.FALSE_POSITIVE, I_.WAIVED} == ISSUE_COMMENT_REQUIRED

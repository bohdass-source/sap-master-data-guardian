"""State machines for issues, duplicate candidates and what they require."""

from app.domain.enums import DuplicateStatus, IssueStatus
from app.domain.permissions import Permission

I_ = IssueStatus
D_ = DuplicateStatus

# (from, to) -> permission needed
ISSUE_TRANSITIONS: dict[tuple[IssueStatus, IssueStatus], Permission] = {
    (I_.OPEN, I_.IN_REVIEW): Permission.ISSUE_EDIT,
    (I_.IN_REVIEW, I_.APPROVED): Permission.ISSUE_DECIDE,
    (I_.IN_REVIEW, I_.REJECTED): Permission.ISSUE_DECIDE,
    (I_.IN_REVIEW, I_.FALSE_POSITIVE): Permission.ISSUE_DECIDE,
    (I_.IN_REVIEW, I_.WAIVED): Permission.ISSUE_DECIDE,
    (I_.APPROVED, I_.RESOLVED): Permission.CORRECTION_APPLY,
    (I_.APPROVED, I_.IN_REVIEW): Permission.ISSUE_DECIDE,
    (I_.REJECTED, I_.IN_REVIEW): Permission.ISSUE_EDIT,
    (I_.FALSE_POSITIVE, I_.IN_REVIEW): Permission.ISSUE_DECIDE,
    (I_.WAIVED, I_.IN_REVIEW): Permission.ISSUE_DECIDE,
}

# Decisions that change what counts as a defect must be justified.
ISSUE_COMMENT_REQUIRED = frozenset({I_.REJECTED, I_.FALSE_POSITIVE, I_.WAIVED})

DUPLICATE_TRANSITIONS: frozenset[tuple[DuplicateStatus, DuplicateStatus]] = frozenset(
    {
        (D_.NEW, D_.IN_REVIEW),
        (D_.IN_REVIEW, D_.CONFIRMED),
        (D_.IN_REVIEW, D_.NOT_DUPLICATE),
        (D_.CONFIRMED, D_.RESOLVED),
        (D_.NOT_DUPLICATE, D_.RESOLVED),
        (D_.CONFIRMED, D_.IN_REVIEW),
        (D_.NOT_DUPLICATE, D_.IN_REVIEW),
    }
)


def allowed_issue_targets(current: IssueStatus, permissions: frozenset[Permission]) -> list[IssueStatus]:
    return [to for (frm, to), need in ISSUE_TRANSITIONS.items() if frm == current and need in permissions]


def allowed_duplicate_targets(current: DuplicateStatus) -> list[DuplicateStatus]:
    return sorted(to for frm, to in DUPLICATE_TRANSITIONS if frm == current)

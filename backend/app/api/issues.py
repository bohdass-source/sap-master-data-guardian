import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import StringConstraints

from app.api.deps import PagingDep, SessionDep, require
from app.domain.enums import EntityType, IssueStatus, ProposalStatus, RuleCategory, Severity
from app.domain.permissions import Permission
from app.models import User
from app.schemas.common import Page, SortOrder
from app.schemas.issues import (
    CommentCreate,
    IssueAssign,
    IssueDetail,
    IssueOut,
    IssueTransition,
    ProposalCreate,
    ProposalDecision,
    ProposalOut,
    RecordChangeCreate,
)
from app.services import corrections
from app.services import issues as service

router = APIRouter(prefix="/quality", tags=["issues"])

Reader = Annotated[User, Depends(require(Permission.DATASET_READ))]
Editor = Annotated[User, Depends(require(Permission.ISSUE_EDIT))]
RuleCode = Annotated[str, StringConstraints(max_length=40, pattern=r"^[A-Za-z0-9-]+$")]


@router.get("/issues")
def list_issues(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID | None = None,
    run_id: uuid.UUID | None = None,
    rule_code: Annotated[list[RuleCode] | None, Query(max_length=50)] = None,
    severity: Annotated[list[Severity] | None, Query()] = None,
    status: Annotated[list[IssueStatus] | None, Query()] = None,
    entity_type: Annotated[list[EntityType] | None, Query()] = None,
    category: RuleCategory | None = None,
    assigned_to: uuid.UUID | Literal["me"] | None = None,
    blocking: bool | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    sort: service.IssueSort = "severity",
    order: Annotated[SortOrder, Query(description="severity: desc = critical first")] = "desc",
) -> Page[IssueOut]:
    """Without `run_id`: findings of the latest completed run of the data set (or of each visible one)."""
    wanted = service.IssueFilter(
        dataset_id=dataset_id,
        run_id=run_id,
        rule_codes=rule_code or [],
        severities=severity or [],
        statuses=status or [],
        entity_types=entity_type or [],
        category=category,
        assigned_to=user.id if assigned_to == "me" else assigned_to,
        blocking=blocking,
        search=search,
    )
    return service.list_issues(
        session, user, wanted, sort=sort, order=order, page=paging.page, page_size=paging.page_size
    )


@router.get("/issues/{issue_id}")
def get_issue(user: Reader, issue_id: uuid.UUID, session: SessionDep) -> IssueDetail:
    return service.get_issue(session, user, issue_id)


@router.post("/issues/{issue_id}/transition")
def transition_issue(
    user: Editor, issue_id: uuid.UUID, payload: IssueTransition, session: SessionDep
) -> IssueDetail:
    return service.transition_issue(session, user, issue_id, payload)


@router.put("/issues/{issue_id}/assignee")
def assign_issue(user: Editor, issue_id: uuid.UUID, payload: IssueAssign, session: SessionDep) -> IssueDetail:
    return service.assign_issue(session, user, issue_id, payload)


@router.post("/issues/{issue_id}/comments")
def add_comment(
    user: Editor, issue_id: uuid.UUID, payload: CommentCreate, session: SessionDep
) -> IssueDetail:
    return service.add_comment(session, user, issue_id, payload)


@router.post("/issues/{issue_id}/proposals")
def create_proposal(
    user: Annotated[User, Depends(require(Permission.CORRECTION_PROPOSE))],
    issue_id: uuid.UUID,
    payload: ProposalCreate,
    session: SessionDep,
) -> IssueDetail:
    return corrections.propose(session, user, issue_id, payload)


@router.get("/proposals")
def list_proposals(
    user: Reader,
    session: SessionDep,
    paging: PagingDep,
    dataset_id: uuid.UUID,
    snapshot_id: uuid.UUID | None = None,
    status: Annotated[list[ProposalStatus] | None, Query()] = None,
) -> Page[ProposalOut]:
    return corrections.list_proposals(
        session,
        user,
        dataset_id=dataset_id,
        snapshot_id=snapshot_id,
        statuses=status or [],
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post("/proposals", status_code=201)
def propose_change(
    user: Annotated[User, Depends(require(Permission.CORRECTION_PROPOSE))],
    payload: RecordChangeCreate,
    session: SessionDep,
) -> ProposalOut:
    return corrections.propose_change(session, user, payload)


@router.post("/proposals/{proposal_id}/decision")
def decide_proposal(
    user: Annotated[User, Depends(require(Permission.ISSUE_DECIDE))],
    proposal_id: uuid.UUID,
    payload: ProposalDecision,
    session: SessionDep,
) -> ProposalOut:
    return corrections.decide(session, user, proposal_id, payload)

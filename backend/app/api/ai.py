import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import SessionDep, SettingsDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.ai import (
    AIStatus,
    ExplainIssueRequest,
    ExplainIssueResponse,
    PrioritiesOut,
    SummarizeRequest,
    SummarizeResponse,
    TicketDraftRequest,
    TicketDraftResponse,
)
from app.services import ai_assistant as service

router = APIRouter(prefix="/ai", tags=["ai"])

AIUser = Annotated[User, Depends(require(Permission.AI_USE))]


@router.get("/status")
def get_status(user: AIUser, settings: SettingsDep) -> AIStatus:
    return service.status(settings)


@router.post("/explain-issue")
def explain_issue(
    payload: ExplainIssueRequest, user: AIUser, session: SessionDep, settings: SettingsDep
) -> ExplainIssueResponse:
    return service.explain_issue(session, user, settings, payload.issue_id, payload.question)


@router.post("/ticket-draft")
def ticket_draft(
    payload: TicketDraftRequest, user: AIUser, session: SessionDep, settings: SettingsDep
) -> TicketDraftResponse:
    return service.draft_ticket(session, user, settings, payload.issue_id)


@router.post("/summarize")
def summarize(
    payload: SummarizeRequest, user: AIUser, session: SessionDep, settings: SettingsDep
) -> SummarizeResponse:
    return service.summarize_run(session, user, settings, payload.run_id)


@router.get("/priorities")
def priorities(run_id: uuid.UUID, user: AIUser, session: SessionDep) -> PrioritiesOut:
    return service.priorities(session, user, run_id)

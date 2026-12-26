from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.api.deps import CurrentUser, SessionDep, require
from app.domain.permissions import Permission
from app.models import User
from app.schemas.profiles import RuleOut, RuleUpdate, RuleVersionOut
from app.services import rules as service

router = APIRouter(prefix="/rules", tags=["rules"])

RuleCode = Annotated[str, Path(max_length=40, pattern=r"^[A-Za-z0-9-]+$")]


@router.get("")
def list_rules(_: CurrentUser, session: SessionDep) -> list[RuleOut]:
    return service.list_rules(session)


@router.patch("/{rule_code}")
def update_rule(
    user: Annotated[User, Depends(require(Permission.RULE_EDIT))],
    rule_code: RuleCode,
    payload: RuleUpdate,
    session: SessionDep,
) -> RuleOut:
    return service.update_rule(session, user, rule_code, payload)


@router.get("/{rule_code}/versions")
def list_versions(_: CurrentUser, rule_code: RuleCode, session: SessionDep) -> list[RuleVersionOut]:
    return service.list_versions(session, rule_code)

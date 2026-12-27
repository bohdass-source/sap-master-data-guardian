"""Request dependencies: database session, current user, permissions, CSRF, pagination."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings, get_settings
from app.core.db import get_session
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import CSRF_HEADER, SESSION_COOKIE, csrf_valid, hash_token
from app.domain.permissions import Permission, has_permission
from app.models import User, UserSession

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def check_origin(request: Request, settings: Settings) -> None:
    """Refuse requests that a browser sends from a foreign page. Other clients send no Origin."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in {o.rstrip("/") for o in settings.allowed_origins}:
        raise ForbiddenError("Anfragen von dieser Herkunft sind nicht erlaubt.", code="origin_rejected")


def get_user_session(request: Request, session: SessionDep, settings: SettingsDep) -> UserSession:
    """Resolve the session cookie and check CSRF for every state-changing request."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise UnauthorizedError("Bitte melden Sie sich an.")
    found = session.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token), UserSession.expires_at > utcnow()
        )
    )
    if found is None or not found.user.is_active:
        raise UnauthorizedError("Ihre Sitzung ist abgelaufen. Bitte melden Sie sich erneut an.")
    if request.method not in SAFE_METHODS:
        check_origin(request, settings)
        if not csrf_valid(token, request.headers.get(CSRF_HEADER), settings.secret_key.get_secret_value()):
            raise ForbiddenError("Ungültiges oder fehlendes CSRF-Token.", code="csrf_failed")
    return found


UserSessionDep = Annotated[UserSession, Depends(get_user_session)]


def get_current_user(user_session: UserSessionDep) -> User:
    return user_session.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(*permissions: Permission) -> Callable[[User], User]:
    """Dependency factory: `user: Annotated[User, Depends(require(Permission.X))]`."""

    def check(user: CurrentUser) -> User:
        if not all(has_permission(user.role, p) for p in permissions):
            raise ForbiddenError("Ihre Rolle erlaubt diese Aktion nicht.")
        return user

    return check


@dataclass(frozen=True, slots=True)
class Paging:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def get_paging(
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
) -> Paging:
    return Paging(page, page_size)


PagingDep = Annotated[Paging, Depends(get_paging)]

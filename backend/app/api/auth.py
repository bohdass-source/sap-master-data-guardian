from fastapi import APIRouter, Request, Response, status

from app.api.deps import SessionDep, SettingsDep, UserSessionDep
from app.core.errors import ForbiddenError
from app.core.security import SESSION_COOKIE
from app.schemas.identity import LoginRequest, SessionInfo
from app.services import auth as service

router = APIRouter(prefix="/auth", tags=["auth"])


def _check_origin(request: Request, allowed: list[str]) -> None:
    """Login has no session yet and therefore no CSRF token: refuse foreign pages by Origin."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in {o.rstrip("/") for o in allowed}:
        raise ForbiddenError("Anmeldung von dieser Herkunft ist nicht erlaubt.", code="origin_rejected")


@router.post("/login")
def login(
    payload: LoginRequest, request: Request, response: Response, session: SessionDep, settings: SettingsDep
) -> SessionInfo:
    _check_origin(request, settings.allowed_origins)
    token, user_session = service.login(session, settings, payload, request.cookies.get(SESSION_COOKIE))
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_ttl_minutes * 60,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return service.session_info(user_session, token, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    user_session: UserSessionDep, response: Response, session: SessionDep, settings: SettingsDep
) -> None:
    service.logout(session, user_session)
    response.delete_cookie(
        SESSION_COOKIE, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure
    )


@router.get("/me")
def me(user_session: UserSessionDep, request: Request, settings: SettingsDep) -> SessionInfo:
    return service.session_info(user_session, request.cookies[SESSION_COOKIE], settings)

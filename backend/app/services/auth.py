"""Login, logout and session information."""

from datetime import timedelta

from argon2 import PasswordHasher
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import Settings
from app.core.errors import UnauthorizedError
from app.core.security import csrf_token_for, hash_password, hash_token, new_session_token, verify_password
from app.domain.permissions import ROLE_PERMISSIONS
from app.models import User, UserSession
from app.schemas.identity import LoginRequest, SessionInfo
from app.services import audit

# One text for every reason. Telling "locked" or "unknown" apart would reveal which accounts exist.
LOGIN_FAILED_DE = (
    "Anmeldung nicht möglich. Benutzername oder Passwort ist falsch, "
    "oder das Konto ist vorübergehend gesperrt."
)


def login(
    session: Session, settings: Settings, payload: LoginRequest, previous_token: str | None
) -> tuple[str, UserSession]:
    """Check the credentials and open a new session. Returns the cookie value and the session."""
    username = payload.username.strip().lower()
    # PostgreSQL cannot store NUL characters, so no such user can exist.
    user = None if "\x00" in username else session.scalar(select(User).where(User.username == username))
    checked_hash = user.password_hash if user else None
    valid = verify_password(payload.password, checked_hash)
    if user is None:
        audit.record(session, None, "auth.login_failed", "user", reason="unknown_user")
        session.commit()
        raise UnauthorizedError(LOGIN_FAILED_DE, code="login_failed")

    # Hashing is done, now decide on the locked row: parallel attempts are counted one by one, and
    # none of them gets past a lock that another one has just triggered.
    session.refresh(user, with_for_update=True)
    now = utcnow()
    failure = _failure_reason(user, valid and user.password_hash == checked_hash)
    if failure:
        locked_now = failure == "wrong_password" and _count_failure(user, settings)
        audit.record(
            session, None, "auth.login_failed", "user", user.id, reason=failure, account_locked=locked_now
        )
        session.commit()
        raise UnauthorizedError(LOGIN_FAILED_DE, code="login_failed")

    user.failed_logins = 0
    user.locked_until = None
    if PasswordHasher().check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    session.execute(delete(UserSession).where(UserSession.expires_at <= now))
    if previous_token:
        session.execute(delete(UserSession).where(UserSession.token_hash == hash_token(previous_token)))
    token = new_session_token()
    user_session = UserSession(
        user=user,
        token_hash=hash_token(token),
        expires_at=now + timedelta(minutes=settings.session_ttl_minutes),
    )
    session.add(user_session)
    audit.record(session, user, "auth.login", "user", user.id)
    session.commit()
    return token, user_session


def _failure_reason(user: User, password_ok: bool) -> str | None:
    if user.locked_until is not None and user.locked_until > utcnow():
        return "locked"
    if not password_ok:
        return "wrong_password"
    return None if user.is_active else "inactive"


def _count_failure(user: User, settings: Settings) -> bool:
    """Count a wrong password. Returns True when this attempt locked the account."""
    user.failed_logins += 1
    if user.failed_logins < settings.login_max_failures:
        return False
    user.failed_logins = 0  # a full set of attempts after the lock has expired
    user.locked_until = utcnow() + timedelta(minutes=settings.login_lock_minutes)
    return True


def logout(session: Session, user_session: UserSession) -> None:
    audit.record(session, user_session.user, "auth.logout", "user", user_session.user_id)
    session.execute(delete(UserSession).where(UserSession.id == user_session.id))
    session.commit()


def end_sessions(session: Session, user: User) -> None:
    session.execute(delete(UserSession).where(UserSession.user_id == user.id))


def session_info(user_session: UserSession, token: str, settings: Settings) -> SessionInfo:
    user = user_session.user
    return SessionInfo(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        permissions=sorted(ROLE_PERMISSIONS[user.role]),
        is_demo=user.is_demo,
        csrf_token=csrf_token_for(token, settings.secret_key.get_secret_value()),
        expires_at=user_session.expires_at,
    )

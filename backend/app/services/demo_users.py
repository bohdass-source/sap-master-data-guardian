"""Demo accounts for local demonstrations. Production refuses to start while any is active."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import MIN_PASSWORD_LENGTH, hash_password, verify_password
from app.domain.enums import Role
from app.models import User
from app.services import audit
from app.services.auth import end_sessions

DEMO_USERS: tuple[tuple[str, str, Role], ...] = (
    ("admin", "Anna Admin (Demo)", Role.ADMIN),
    ("consultant", "Carsten Berater (Demo)", Role.SAP_CONSULTANT),
    ("steward", "Stefanie Datenpflege (Demo)", Role.DATA_STEWARD),
    ("reviewer", "Rainer Prüfer (Demo)", Role.REVIEWER),
    ("auditor", "Agnes Revision (Demo)", Role.AUDITOR),
    ("employee", "Emil Mitarbeiter (Demo)", Role.EMPLOYEE),
)


def ensure_no_demo_users(session: Session, settings: Settings) -> None:
    """Raise when a production instance still has active demo accounts with a shared password."""
    if settings.environment != "production":
        return
    names = session.scalars(
        select(User.username).where(User.is_demo.is_(True), User.is_active.is_(True)).order_by(User.username)
    ).all()
    if names:
        raise RuntimeError(
            f"Refusing to run in production with active demo users: {', '.join(names)}. "
            "Deactivate them with: python -m app.cli disable-demo-users"
        )


def disable_demo_users(session: Session) -> int:
    users = session.scalars(
        select(User).where(User.is_demo.is_(True), User.is_active.is_(True)).with_for_update()
    ).all()
    for user in users:
        user.is_active = False
        end_sessions(session, user)
        audit.record(session, None, "user.updated", "user", user.id, changed=["is_active"], is_active=False)
    session.commit()
    return len(users)


def seed_demo_users(session: Session, password: str) -> list[User]:
    """Create or restore the demo accounts, all with the given password. Idempotent."""
    if get_settings().environment == "production":
        raise RuntimeError("Demo users are not allowed in production.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The demo password needs at least {MIN_PASSWORD_LENGTH} characters.")

    names = [name for name, _, _ in DEMO_USERS]
    existing = {
        u.username: u for u in session.scalars(select(User).where(User.username.in_(names)).with_for_update())
    }
    taken = sorted(u.username for u in existing.values() if not u.is_demo)
    if taken:
        raise ValueError(f"These user names belong to real accounts and are not replaced: {', '.join(taken)}")

    password_hash: str | None = None
    result = []
    for username, display_name, role in DEMO_USERS:
        user = existing.get(username)
        if user is None:
            password_hash = password_hash or hash_password(password)
            user = User(
                username=username,
                display_name=display_name,
                role=role,
                password_hash=password_hash,
                is_demo=True,
            )
            session.add(user)
            session.flush()
            audit.record(session, None, "user.created", "user", user.id, role=role.value, demo=True)
        else:
            _restore(session, user, role, password)
        result.append(user)
    session.commit()
    return result


def _restore(session: Session, user: User, role: Role, password: str) -> None:
    changed = []
    if user.role != role:
        user.role = role
        changed.append("role")
    if not user.is_active:
        user.is_active = True
        changed.append("is_active")
    if not verify_password(password, user.password_hash):
        user.password_hash = hash_password(password)
        changed.append("password")
    user.failed_logins = 0
    user.locked_until = None
    if changed:
        end_sessions(session, user)
        audit.record(session, None, "user.updated", "user", user.id, changed=changed, role=role.value)

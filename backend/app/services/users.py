"""User administration."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.security import hash_password
from app.domain.enums import Role
from app.models import User
from app.schemas.common import UserRef
from app.schemas.identity import UserCreate, UserOut, UserUpdate
from app.services import audit
from app.services.auth import end_sessions


def list_users(session: Session) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in session.scalars(select(User).order_by(User.username))]


def directory(session: Session) -> list[UserRef]:
    """Active users, for sharing and assignment dialogs."""
    rows = session.scalars(
        select(User).where(User.is_active.is_(True)).order_by(User.display_name, User.username)
    )
    return [UserRef.model_validate(u) for u in rows]


def create_user(session: Session, actor: User | None, payload: UserCreate) -> UserOut:
    """`actor` is None when the CLI creates the first administrator."""
    user = User(
        username=payload.username,
        display_name=payload.display_name,
        role=payload.role,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Der Benutzername ist bereits vergeben.", code="username_taken") from exc
    audit.record(session, actor, "user.created", "user", user.id, role=user.role.value)
    session.commit()
    return UserOut.model_validate(user)


def update_user(session: Session, actor: User, user_id: uuid.UUID, payload: UserUpdate) -> UserOut:
    # Lock all active administrators first (always in the same order), so that two parallel
    # requests cannot remove the last two of them.
    admins = set(
        session.scalars(
            select(User.id)
            .where(User.role == Role.ADMIN, User.is_active.is_(True))
            .order_by(User.id)
            .with_for_update()
        )
    )
    user = session.scalar(
        select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFoundError("Der Benutzer wurde nicht gefunden.")

    new_role = payload.role or user.role
    new_active = user.is_active if payload.is_active is None else payload.is_active
    if user.id in admins and (new_role != Role.ADMIN or not new_active):
        if user.id == actor.id:
            raise ConflictError(
                "Sie können Ihr eigenes Administratorkonto weder deaktivieren noch herabstufen.",
                code="self_demotion",
            )
        if admins == {user.id}:
            raise ConflictError("Es muss mindestens ein aktiver Administrator bleiben.", code="last_admin")

    changed: list[str] = []
    if payload.display_name is not None and payload.display_name != user.display_name:
        user.display_name = payload.display_name
        changed.append("display_name")
    if new_role != user.role:
        user.role = new_role
        changed.append("role")
    if new_active != user.is_active:
        user.is_active = new_active
        changed.append("is_active")
    if payload.password is not None:
        user.password_hash = hash_password(payload.password)
        user.failed_logins = 0
        user.locked_until = None
        changed.append("password")
    if {"role", "is_active", "password"} & set(changed):
        end_sessions(session, user)
    if changed:
        audit.record(
            session,
            actor,
            "user.updated",
            "user",
            user.id,
            changed=changed,
            role=user.role.value,
            is_active=user.is_active,
        )
    session.commit()
    return UserOut.model_validate(user)

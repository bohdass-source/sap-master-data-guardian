"""Small helpers to turn user ids into API references without N+1 queries."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.common import UserRef


def user_refs(session: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = session.execute(select(User.id, User.display_name).where(User.id.in_(wanted)))
    return {row.id: UserRef(id=row.id, display_name=row.display_name) for row in rows}


def user_ref(session: Session, user_id: uuid.UUID) -> UserRef:
    return user_refs(session, [user_id])[user_id]

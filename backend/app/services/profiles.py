"""Migration profiles: what a scenario requires and when it blocks."""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import ConflictError, NotFoundError, ValidationFailedError
from app.models import MigrationProfile, QualityRule, User
from app.schemas.profiles import ProfileConfig, ProfileCreate, ProfileOut, ProfileUpdate
from app.services import audit


def list_profiles(session: Session) -> list[ProfileOut]:
    rows = session.scalars(
        select(MigrationProfile).order_by(MigrationProfile.is_builtin.desc(), MigrationProfile.name_de)
    )
    return [ProfileOut.model_validate(p) for p in rows]


def _check_rule_codes(session: Session, config: ProfileConfig) -> None:
    used = {*config.blocking_rules, *config.warning_rules, *config.rule_thresholds}
    unknown = sorted(used - set(session.scalars(select(QualityRule.rule_code))))
    if unknown:
        raise ValidationFailedError(
            f"Das Profil verweist auf unbekannte Regeln: {', '.join(unknown)}.",
            details={"unknown_rules": unknown},
        )


def create_profile(session: Session, user: User, payload: ProfileCreate) -> ProfileOut:
    _check_rule_codes(session, payload.configuration)
    profile = MigrationProfile(
        code=payload.code,
        name_de=payload.name_de,
        description_de=payload.description_de,
        configuration=payload.configuration.model_dump(mode="json"),
    )
    session.add(profile)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("Der Profilcode ist bereits vergeben.", code="profile_code_taken") from exc
    audit.record(session, user, "profile.created", "profile", profile.id, code=profile.code)
    session.commit()
    return ProfileOut.model_validate(profile)


def update_profile(session: Session, user: User, profile_id: uuid.UUID, payload: ProfileUpdate) -> ProfileOut:
    """Past runs are not affected: they keep a copy of the configuration they were made with."""
    profile = session.scalar(
        select(MigrationProfile).where(MigrationProfile.id == profile_id).with_for_update()
    )
    if profile is None:
        raise NotFoundError("Das Migrationsprofil wurde nicht gefunden.")
    values = payload.model_dump(mode="json", exclude_none=True, include={"name_de", "description_de"})
    if payload.configuration is not None:
        _check_rule_codes(session, payload.configuration)
        values["configuration"] = payload.configuration.model_dump(mode="json")
    changed = [name for name, value in values.items() if value != getattr(profile, name)]
    if changed:
        for name in changed:
            setattr(profile, name, values[name])
        profile.updated_at = utcnow()
        audit.record(
            session, user, "profile.updated", "profile", profile.id, code=profile.code, changed=changed
        )
    session.commit()
    return ProfileOut.model_validate(profile)

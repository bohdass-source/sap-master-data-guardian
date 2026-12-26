"""Configurable field mapping. It documents decisions; it is not an SAP migration template."""

import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFoundError, ValidationFailedError
from app.domain.catalog import CATALOG
from app.domain.enums import MappingStatus
from app.models import MappingProfile, User
from app.schemas.reports import MappingEntry, MappingProfileOut, MappingProfileUpdate
from app.services import audit


def to_out(profile: MappingProfile) -> MappingProfileOut:
    entries = [MappingEntry.model_validate(e) for e in profile.entries]
    counts = Counter(e.status for e in entries)
    return MappingProfileOut(
        id=profile.id,
        code=profile.code,
        name_de=profile.name_de,
        description_de=profile.description_de,
        entries=entries,
        status_counts={s: counts[s] for s in MappingStatus},
        updated_at=profile.updated_at,
    )


def list_profiles(session: Session) -> list[MappingProfileOut]:
    return [to_out(p) for p in session.scalars(select(MappingProfile).order_by(MappingProfile.name_de))]


def get_profile(session: Session, profile_id: uuid.UUID, *, lock: bool = False) -> MappingProfile:
    profile = session.get(MappingProfile, profile_id, with_for_update=lock or None)
    if profile is None:
        raise NotFoundError("Das Mapping-Profil wurde nicht gefunden.")
    return profile


def _validate(entries: list[MappingEntry]) -> None:
    seen: set[tuple[str, str]] = set()
    for entry in entries:
        definition = CATALOG[entry.entity_type]
        label = f"{definition.label_de}: {entry.source_field}"
        if entry.source_field not in definition.field_names:
            raise ValidationFailedError(f"Unbekanntes Quellfeld ({label}).")
        if (entry.entity_type, entry.source_field) in seen:
            raise ValidationFailedError(f"Das Quellfeld ist mehrfach zugeordnet ({label}).")
        seen.add((entry.entity_type, entry.source_field))
        needs_target = entry.status in (MappingStatus.MAPPED, MappingStatus.VALIDATED)
        if needs_target and not (entry.target_object.strip() and entry.target_field.strip()):
            raise ValidationFailedError(f"Für diesen Status fehlen Zielobjekt oder Zielfeld ({label}).")


def update_profile(
    session: Session, user: User, profile_id: uuid.UUID, payload: MappingProfileUpdate
) -> MappingProfileOut:
    profile = get_profile(session, profile_id, lock=True)
    if payload.entries is not None:
        _validate(payload.entries)
        profile.entries = [e.model_dump(mode="json") for e in payload.entries]
    if payload.name_de is not None:
        profile.name_de = payload.name_de
    if payload.description_de is not None:
        profile.description_de = payload.description_de
    profile.updated_at = utcnow()
    audit.record(
        session,
        user,
        "mapping.updated",
        "mapping_profile",
        profile.id,
        fields=sorted(payload.model_fields_set),
    )
    session.commit()
    return to_out(profile)

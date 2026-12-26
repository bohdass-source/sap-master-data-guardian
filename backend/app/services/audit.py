"""Audit trail. Events are written in the same transaction as the change they describe."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditEvent, User

# action -> German label for timelines
ACTION_LABELS: dict[str, str] = {
    "auth.login": "Anmeldung",
    "auth.login_failed": "Fehlgeschlagene Anmeldung",
    "auth.logout": "Abmeldung",
    "user.created": "Benutzer angelegt",
    "user.updated": "Benutzer geändert",
    "dataset.created": "Datensatz angelegt",
    "dataset.shared": "Freigabe geändert",
    "dataset.deleted": "Datensatz gelöscht",
    "dataset.purged": "Datensatz endgültig entfernt",
    "import.staged": "Import in Staging geladen",
    "import.mapping_changed": "Spaltenzuordnung geändert",
    "import.committed": "Import übernommen",
    "import.discarded": "Import verworfen",
    "snapshot.corrected": "Bereinigte Version erstellt",
    "assessment.requested": "Prüfung angefordert",
    "assessment.completed": "Datenqualitätsprüfung abgeschlossen",
    "assessment.failed": "Prüfung fehlgeschlagen",
    "issue.status_changed": "Status des Befunds geändert",
    "issue.assigned": "Befund zugewiesen",
    "issue.commented": "Kommentar hinzugefügt",
    "proposal.created": "Korrektur vorgeschlagen",
    "proposal.approved": "Korrektur freigegeben",
    "proposal.rejected": "Korrektur abgelehnt",
    "duplicate.status_changed": "Dublettenentscheidung geändert",
    "rule.updated": "Regel geändert",
    "profile.created": "Migrationsprofil angelegt",
    "profile.updated": "Migrationsprofil geändert",
    "mapping.updated": "Mapping-Profil geändert",
    "report.generated": "Bericht erstellt",
    "report.downloaded": "Bericht heruntergeladen",
    "report.deleted": "Bericht gelöscht",
    "ai.generated": "Erläuterung erzeugt",
    "records.unmasked": "Personenbezogene Daten eingeblendet",
}

SYSTEM_ACTOR = "System"


def record(
    session: Session,
    actor: User | None,
    action: str,
    object_type: str,
    object_id: object = None,
    *,
    dataset_id: uuid.UUID | None = None,
    **details: Any,
) -> None:
    """Add an event. Never pass master data values, passwords or tokens in `details`."""
    if action not in ACTION_LABELS:
        raise ValueError(f"unknown audit action: {action}")
    session.add(
        AuditEvent(
            actor_id=actor.id if actor else None,
            actor_name=actor.display_name if actor else SYSTEM_ACTOR,
            action=action,
            object_type=object_type,
            object_id=None if object_id is None else str(object_id),
            dataset_id=dataset_id,
            details=details,
        )
    )

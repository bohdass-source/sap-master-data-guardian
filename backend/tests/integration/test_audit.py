from collections.abc import Callable

import pytest
from app.domain.enums import Role
from app.models import AuditEvent, User
from app.services import audit
from sqlalchemy import select
from sqlalchemy.orm import Session

from api_factories import make_dataset
from conftest import ApiClient

AUDIT = "/api/v1/audit"


def test_events_newest_first_with_filters(client_for: Callable[..., ApiClient], db: Session) -> None:
    client = client_for(Role.AUDITOR)
    user = db.scalars(select(User)).one()
    dataset, _ = make_dataset(db, user)
    audit.record(db, user, "dataset.created", "dataset", dataset.id, dataset_id=dataset.id)
    audit.record(db, None, "assessment.completed", "assessment", None, dataset_id=dataset.id, issues=3)
    db.commit()

    page = client.get(AUDIT).json()
    assert [e["action"] for e in page["items"]] == ["assessment.completed", "dataset.created", "auth.login"]
    assert page["total"] == 3
    assert page["items"][0]["actor_name"] == "System"
    assert page["items"][0]["action_label"] == "Datenqualitätsprüfung abgeschlossen"
    assert page["items"][0]["details"] == {"issues": 3}

    def actions(**params: object) -> list[str]:
        return [e["action"] for e in client.get(AUDIT, params=params).json()["items"]]

    assert actions(dataset_id=dataset.id) == ["assessment.completed", "dataset.created"]
    assert actions(action="auth.login") == ["auth.login"]
    assert actions(object_type="dataset") == ["dataset.created"]
    assert actions(page=2, page_size=2) == ["auth.login"]


@pytest.mark.parametrize("role", [Role.SAP_CONSULTANT, Role.DATA_STEWARD, Role.REVIEWER])
def test_other_roles_have_no_access(client_for: Callable[..., ApiClient], role: Role) -> None:
    assert client_for(role).get(AUDIT).status_code == 403


def test_unknown_actions_cannot_be_recorded(db: Session) -> None:
    with pytest.raises(ValueError, match="unknown audit action"):
        audit.record(db, None, "something.else", "dataset")


def test_every_recorded_action_has_a_label(client_for: Callable[..., ApiClient], db: Session) -> None:
    client_for(Role.AUDITOR)
    assert set(db.scalars(select(AuditEvent.action))) <= set(audit.ACTION_LABELS)

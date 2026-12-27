import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from app import cli
from app.core.config import Settings
from app.core.db import session_scope
from app.core.errors import ConflictError
from app.domain.enums import Role
from app.main import create_app
from app.models import AuditEvent, User
from app.schemas.identity import UserUpdate
from app.services import users
from app.services.demo_users import DEMO_USERS, ensure_no_demo_users, seed_demo_users
from sqlalchemy import select
from sqlalchemy.orm import Session

from conftest import PASSWORD, ApiClient

USERS = "/api/v1/users"
ME = "/api/v1/auth/me"
ClientFor = Callable[..., ApiClient]
MakeUser = Callable[..., User]
PRODUCTION = Settings(
    environment="production", secret_key="x" * 32, cookie_secure=True, demo_password=None, seed_demo=False
)


def _id(client: ApiClient) -> str:
    return str(client.get(ME).json()["id"])


def test_create_and_list_users(client_for: ClientFor, anonymous: ApiClient, db: Session) -> None:
    admin = client_for(Role.ADMIN)
    body = {"username": "neu", "display_name": "Neue Person", "role": "reviewer", "password": PASSWORD}
    created = admin.post(USERS, json=body)
    assert created.status_code == 201
    assert "password" not in created.text
    assert [u["username"] for u in admin.get(USERS).json()] == ["admin", "neu"]
    anonymous.login("neu")
    assert anonymous.get(ME).json()["role"] == "reviewer"

    duplicate = admin.post(USERS, json=body)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "username_taken"
    actions = db.scalars(select(AuditEvent.action)).all()
    assert actions.count("user.created") == 1


def test_short_password_is_refused_and_not_echoed(client_for: ClientFor) -> None:
    body = {"username": "neu", "display_name": "N", "role": "reviewer", "password": "zu-kurz"}
    response = client_for(Role.ADMIN).post(USERS, json=body)
    assert response.status_code == 422
    assert "zu-kurz" not in response.text


def test_directory_lists_active_users_for_every_role(client_for: ClientFor, db: Session) -> None:
    auditor = client_for(Role.AUDITOR)
    client_for(Role.REVIEWER)
    db.scalars(select(User).where(User.username == "reviewer")).one().is_active = False
    db.commit()
    assert auditor.get(f"{USERS}/directory").json() == [
        {"id": _id(auditor), "display_name": "Auditor"},
    ]


@pytest.mark.parametrize(
    "change",
    [{"password": "Neues-Passwort-2026"}, {"role": "auditor"}, {"is_active": False}],  # gitleaks:allow
)
def test_security_relevant_changes_end_the_sessions(client_for: ClientFor, change: dict[str, object]) -> None:
    admin, reviewer = client_for(Role.ADMIN), client_for(Role.REVIEWER)
    assert admin.patch(f"{USERS}/{_id(reviewer)}", json=change).status_code == 200
    assert reviewer.get(ME).status_code == 401
    assert admin.get(ME).status_code == 200


def test_changing_the_display_name_keeps_the_session(client_for: ClientFor, db: Session) -> None:
    admin, reviewer = client_for(Role.ADMIN), client_for(Role.REVIEWER)
    response = admin.patch(f"{USERS}/{_id(reviewer)}", json={"display_name": "Anders", "role": "reviewer"})
    assert response.json()["display_name"] == "Anders"
    assert reviewer.get(ME).status_code == 200
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).one()
    assert event.details["changed"] == ["display_name"]


def test_password_reset_unlocks_the_account(client_for: ClientFor, db: Session, anonymous: ApiClient) -> None:
    admin, reviewer = client_for(Role.ADMIN), client_for(Role.REVIEWER)
    for _ in range(5):
        anonymous.post("/api/v1/auth/login", json={"username": "reviewer", "password": "falsch"})
    admin.patch(f"{USERS}/{_id(reviewer)}", json={"password": "Neues-Passwort-2026"})  # gitleaks:allow
    anonymous.login("reviewer", "Neues-Passwort-2026")


@pytest.mark.parametrize("change", [{"role": "auditor"}, {"is_active": False}])
def test_admin_cannot_remove_own_rights(client_for: ClientFor, change: dict[str, object]) -> None:
    admin = client_for(Role.ADMIN)
    client_for(Role.ADMIN, "zweite")
    response = admin.patch(f"{USERS}/{_id(admin)}", json=change)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "self_demotion"
    assert admin.get(ME).status_code == 200


def test_last_admin_stays_when_two_admins_demote_each_other(db: Session, make_user: MakeUser) -> None:
    first, second = make_user(Role.ADMIN, "erste"), make_user(Role.ADMIN, "zweite")

    def demote(pair: tuple[uuid.UUID, uuid.UUID]) -> bool:
        actor_id, target_id = pair
        with session_scope() as session:
            actor = session.get_one(User, actor_id)
            try:
                users.update_user(session, actor, target_id, UserUpdate(role=Role.AUDITOR))
            except ConflictError as exc:
                assert exc.code == "last_admin"  # noqa: PT017 - the other thread may win
                return False
            return True

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(demote, [(first.id, second.id), (second.id, first.id)]))
    assert sorted(results) == [False, True]
    assert len(db.scalars(select(User.id).where(User.role == Role.ADMIN)).all()) == 1


def test_unknown_user_is_404(client_for: ClientFor) -> None:
    assert client_for(Role.ADMIN).patch(f"{USERS}/{uuid.uuid4()}", json={}).status_code == 404


def test_demo_users_are_idempotent_and_marked(db: Session, anonymous: ApiClient) -> None:
    first = {u.username: u.id for u in seed_demo_users(db, PASSWORD)}
    db.scalars(select(User).where(User.username == "steward")).one().is_active = False
    db.commit()
    second = seed_demo_users(db, "Anderes-Passwort-26")
    assert {u.username: u.id for u in second} == first
    assert {u.username for u in second} == {
        "admin",
        "consultant",
        "steward",
        "reviewer",
        "auditor",
        "employee",
    }
    assert {u.role for u in second} == set(Role)
    assert all(u.is_demo and u.is_active and u.display_name.endswith("(Demo)") for u in second)
    anonymous.login("steward", "Anderes-Passwort-26")
    assert len(DEMO_USERS) == 6


def test_demo_users_never_replace_a_real_account(db: Session, make_user: MakeUser) -> None:
    make_user(Role.ADMIN, "admin")
    with pytest.raises(ValueError, match="admin"):
        seed_demo_users(db, PASSWORD)
    assert db.scalars(select(User.username)).all() == ["admin"]


def test_demo_users_need_a_long_password(db: Session) -> None:
    with pytest.raises(ValueError, match="12"):
        seed_demo_users(db, "kurz")


def test_production_refuses_demo_users(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    ensure_no_demo_users(db, PRODUCTION)
    seed_demo_users(db, PASSWORD)
    ensure_no_demo_users(db, Settings(environment="test"))
    with pytest.raises(RuntimeError, match="steward"):
        ensure_no_demo_users(db, PRODUCTION)
    db.rollback()

    monkeypatch.setattr("app.main.get_settings", lambda: PRODUCTION)
    monkeypatch.setattr("app.services.demo_users.get_settings", lambda: PRODUCTION)
    with pytest.raises(RuntimeError, match="active demo users"), ApiClient(create_app()):
        pass
    with pytest.raises(RuntimeError, match="not allowed"):
        seed_demo_users(db, PASSWORD)

    assert cli.main(["disable-demo-users"]) == 0
    with ApiClient(create_app()) as client:
        assert client.get("/health").status_code == 200


def test_cli_create_admin(
    db: Session, anonymous: ApiClient, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    command = ["create-admin", "--username", "Chefin", "--display-name", "Die Chefin"]
    monkeypatch.setenv("ADMIN_PASSWORD", "zu-kurz")
    assert cli.main(command) == 1
    output = capsys.readouterr()
    assert "zu-kurz" not in output.out + output.err

    monkeypatch.delenv("ADMIN_PASSWORD")
    monkeypatch.setattr("getpass.getpass", lambda _: PASSWORD)
    assert cli.main(command) == 0
    anonymous.login("chefin")
    assert anonymous.get(ME).json()["role"] == "admin"
    assert cli.main(command) == 1, "the name is taken"
    assert PASSWORD not in capsys.readouterr().out


def test_cli_seed_demo_users(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.cli.get_settings", lambda: Settings(demo_password=PASSWORD))
    assert cli.main(["seed-demo-users"]) == 0
    assert len(db.scalars(select(User)).all()) == 6


def test_cli_has_no_password_argument() -> None:
    with pytest.raises(SystemExit):
        cli.main(["create-admin", "--username", "x", "--display-name", "x", "--password", "geheim"])

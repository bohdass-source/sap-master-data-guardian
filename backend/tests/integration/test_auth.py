from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from app.core.clock import utcnow
from app.core.config import Settings, get_settings
from app.core.db import session_scope
from app.core.errors import UnauthorizedError
from app.core.security import hash_token
from app.domain.enums import Role
from app.models import AuditEvent, User, UserSession
from app.schemas.identity import LoginRequest
from app.services import auth
from argon2 import PasswordHasher
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from conftest import PASSWORD, ApiClient

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
MakeUser = Callable[..., User]


def _login(client: ApiClient, username: str, password: str = PASSWORD, **headers: str) -> int:
    body = {"username": username, "password": password}
    return client.post(LOGIN, json=body, headers=headers).status_code


def test_login_returns_role_permissions_and_csrf_token(anonymous: ApiClient, make_user: MakeUser) -> None:
    make_user(Role.AUDITOR)
    response = anonymous.post(LOGIN, json={"username": " Auditor ", "password": PASSWORD})
    assert response.status_code == 200
    info = response.json()
    assert info["role"] == "auditor"
    assert info["permissions"] == ["audit:read", "dataset:read", "dataset:read_all", "report:read"]
    assert len(info["csrf_token"]) == 64
    assert anonymous.get(ME).json() == info


def test_me_requires_a_session(anonymous: ApiClient) -> None:
    response = anonymous.get(ME)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_every_login_failure_looks_the_same(anonymous: ApiClient, db: Session, make_user: MakeUser) -> None:
    make_user(Role.REVIEWER)
    inactive = make_user(Role.AUDITOR)
    locked = make_user(Role.ADMIN)
    inactive.is_active = False
    locked.locked_until = utcnow() + timedelta(minutes=5)
    db.commit()
    answers = set()
    for username, password in (
        ("nobody", PASSWORD),
        ("nul\x00byte", PASSWORD),
        ("reviewer", "falsches-passwort"),
        ("auditor", PASSWORD),
        ("admin", PASSWORD),
    ):
        response = anonymous.post(LOGIN, json={"username": username, "password": password})
        error = response.json()["error"]
        answers.add((response.status_code, error["code"], error["message"]))
        assert "set-cookie" not in response.headers
    assert len(answers) == 1


def test_unknown_user_costs_the_same_hashing_work(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []
    monkeypatch.setattr(auth, "verify_password", lambda *args: calls.append(args) or False)
    with pytest.raises(UnauthorizedError):
        auth.login(db, get_settings(), LoginRequest(username="nobody", password="x"), None)
    assert calls == [("x", None)]  # verify_password then hashes against a dummy


def test_login_failures_are_audited_without_the_entered_name(
    anonymous: ApiClient, db: Session, make_user: MakeUser
) -> None:
    user = make_user(Role.REVIEWER)
    _login(anonymous, "mein-geheimes-passwort", "x")
    _login(anonymous, "reviewer", "falsch")
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()
    assert [(e.action, e.object_id, e.details) for e in events] == [
        ("auth.login_failed", None, {"reason": "unknown_user"}),
        ("auth.login_failed", str(user.id), {"reason": "wrong_password", "account_locked": False}),
    ]


def test_account_is_locked_after_repeated_failures(
    anonymous: ApiClient, db: Session, make_user: MakeUser
) -> None:
    user = make_user(Role.REVIEWER)
    for _ in range(get_settings().login_max_failures):
        assert _login(anonymous, "reviewer", "falsch") == 401
    assert _login(anonymous, "reviewer") == 401, "the right password must not work while locked"

    db.refresh(user)
    assert user.locked_until is not None
    user.locked_until = utcnow() - timedelta(seconds=1)
    db.commit()
    assert _login(anonymous, "reviewer", "falsch") == 401, "one failure after the lock does not lock again"
    assert _login(anonymous, "reviewer") == 200
    db.refresh(user)
    assert (user.failed_logins, user.locked_until) == (0, None)


def test_successful_login_resets_the_counter(anonymous: ApiClient, db: Session, make_user: MakeUser) -> None:
    user = make_user(Role.REVIEWER)
    for _ in range(get_settings().login_max_failures - 1):
        _login(anonymous, "reviewer", "falsch")
    assert _login(anonymous, "reviewer") == 200
    db.refresh(user)
    assert user.failed_logins == 0


def test_parallel_failures_are_all_counted(db: Session, make_user: MakeUser) -> None:
    user = make_user(Role.REVIEWER)
    settings = Settings(login_max_failures=100)

    def attempt(_: int) -> None:
        with session_scope() as session, pytest.raises(UnauthorizedError):
            auth.login(session, settings, LoginRequest(username="reviewer", password="falsch"), None)

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(attempt, range(24)))
    db.refresh(user)
    assert user.failed_logins == 24


def test_each_login_creates_a_new_session_and_replaces_the_old_one(
    anonymous: ApiClient, db: Session, make_user: MakeUser
) -> None:
    make_user(Role.REVIEWER)
    anonymous.login("reviewer")
    first = anonymous.cookies["guardian_session"]
    anonymous.login("reviewer")
    second = anonymous.cookies["guardian_session"]
    assert first != second
    hashes = db.scalars(select(UserSession.token_hash)).all()
    assert hashes == [hash_token(second)], "only a hash is stored and the replaced session is gone"


def test_expired_session_is_rejected_and_cleaned_up(
    client_for: Callable[..., ApiClient], db: Session
) -> None:
    client = client_for(Role.REVIEWER)
    assert client.get(ME).status_code == 200
    db.execute(update(UserSession).values(expires_at=utcnow() - timedelta(seconds=1)))
    db.commit()
    assert client.get(ME).status_code == 401
    client_for(Role.AUDITOR)
    assert db.scalar(select(func.count()).select_from(UserSession)) == 1


def test_logout_ends_the_session(client_for: Callable[..., ApiClient]) -> None:
    client = client_for(Role.REVIEWER)
    token = client.cookies["guardian_session"]
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    client.cookies.set("guardian_session", token)
    assert client.get(ME).status_code == 401


def test_outdated_password_hash_is_renewed(anonymous: ApiClient, db: Session, make_user: MakeUser) -> None:
    user = make_user(Role.REVIEWER)
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash(PASSWORD)
    user.password_hash = weak
    db.commit()
    assert _login(anonymous, "reviewer") == 200
    db.refresh(user)
    assert user.password_hash != weak
    assert not PasswordHasher().check_needs_rehash(user.password_hash)
    assert _login(anonymous, "reviewer") == 200


@pytest.mark.parametrize(
    ("origin", "expected"),
    [("http://localhost:3000", 200), ("https://evil.example", 403), ("null", 403), (None, 200)],
)
def test_login_checks_the_origin(
    anonymous: ApiClient, make_user: MakeUser, origin: str | None, expected: int
) -> None:
    make_user(Role.REVIEWER)
    headers = {} if origin is None else {"Origin": origin}
    assert _login(anonymous, "reviewer", **headers) == expected


@pytest.mark.parametrize(
    ("origin", "expected"),
    [("http://localhost:3000", 204), ("https://evil.example", 403), ("null", 403), (None, 204)],
)
def test_changes_check_the_origin_too(
    client_for: Callable[..., ApiClient], origin: str | None, expected: int
) -> None:
    client = client_for(Role.REVIEWER)
    headers = {} if origin is None else {"Origin": origin}
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == expected

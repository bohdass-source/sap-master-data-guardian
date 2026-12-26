"""Response headers, cookie flags, error format and guarantees enforced by the database."""

from collections.abc import Callable
from http.cookies import SimpleCookie

import pytest
from app.core.config import Settings, get_settings
from app.domain.enums import Role
from app.main import create_app
from app.models import ENTITY_MODELS, ReviewDecision, User
from app.services import audit
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from api_factories import make_dataset, make_issue, make_run
from conftest import PASSWORD, ApiClient


@pytest.mark.parametrize("secure", [False, True])
def test_session_cookie_flags(db: Session, make_user: Callable[..., User], secure: bool) -> None:
    make_user(Role.REVIEWER)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(cookie_secure=secure, session_ttl_minutes=30)
    with ApiClient(app, base_url="https://testserver") as client:
        response = client.post("/api/v1/auth/login", json={"username": "reviewer", "password": PASSWORD})
        cookie = SimpleCookie(response.headers["set-cookie"])["guardian_session"]
        assert cookie["httponly"] is True
        assert cookie["samesite"] == "lax"
        assert cookie["path"] == "/"
        assert cookie["domain"] == ""
        assert cookie["max-age"] == "1800"
        assert bool(cookie["secure"]) is secure
        assert len(cookie.value) >= 43
        assert cookie.value not in response.text


@pytest.mark.parametrize("path", ["/health", "/api/v1/auth/me", "/api/v1/gibt-es-nicht"])
def test_security_headers_are_always_set(anonymous: ApiClient, path: str) -> None:
    headers = anonymous.get(path).headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert headers["Cache-Control"] == "no-store"
    assert len(headers["X-Request-ID"]) == 32


def test_no_cors_headers_for_foreign_origins(anonymous: ApiClient) -> None:
    response = anonymous.get("/api/v1/auth/me", headers={"Origin": "https://evil.example"})
    assert not [h for h in response.headers if h.startswith("access-control-")]


def test_errors_have_one_format(anonymous: ApiClient) -> None:
    for response in (
        anonymous.get("/api/v1/auth/me"),
        anonymous.get("/api/v1/gibt-es-nicht"),
        anonymous.post("/api/v1/auth/login", json={"username": "x", "password": "geheim", "extra": "y"}),
    ):
        error = response.json()["error"]
        assert set(error) == {"code", "message", "details", "request_id"}
        assert error["request_id"] == response.headers["X-Request-ID"]
        assert "geheim" not in response.text


def test_unexpected_errors_reveal_nothing(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("SELECT secret FROM users")

    monkeypatch.setattr("app.api.auth.service.login", fail)
    with ApiClient(create_app(), raise_server_exceptions=False) as client:
        response = client.post("/api/v1/auth/login", json={"username": "x", "password": "y"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "secret" not in response.text


def test_database_errors_do_not_contain_values(db: Session) -> None:
    """The log shows the text of unexpected errors, and parameters may be personal data."""
    with pytest.raises(DBAPIError) as caught:
        db.execute(text("SELECT no_such_column WHERE 'x' = :name"), {"name": "Musterfrau"})
    db.rollback()
    assert "Musterfrau" not in str(caught.value)


def test_docs_are_off_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(environment="production", secret_key="x" * 32, cookie_secure=True)
    monkeypatch.setattr("app.main.get_settings", lambda: settings)
    client = ApiClient(create_app())  # without startup, so no database is needed
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def _refused(db: Session, statement: str, message: str) -> None:
    with pytest.raises(DBAPIError, match=message):
        db.execute(text(statement))
    db.rollback()


def test_audit_trail_and_decisions_are_append_only(db: Session, make_user: Callable[..., User]) -> None:
    user = make_user(Role.ADMIN)
    issue = make_issue(db, make_run(db, make_dataset(db, user)[1]))
    audit.record(db, user, "auth.login", "user", user.id)
    db.add(
        ReviewDecision(
            subject_type="issue",
            subject_id=issue.id,
            from_status="open",
            to_status="waived",
            decided_by=user.id,
        )
    )
    db.commit()
    for table, column in (("audit_events", "action"), ("review_decisions", "comment")):
        _refused(db, f"UPDATE {table} SET {column} = 'x'", "immutable")  # noqa: S608
        _refused(db, f"DELETE FROM {table}", "immutable")  # noqa: S608
        assert db.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 1  # noqa: S608


def test_snapshots_cannot_be_changed(db: Session, make_user: Callable[..., User]) -> None:
    make_dataset(db, make_user(Role.ADMIN))
    _refused(db, "UPDATE business_partners SET city = 'Kiel'", "snapshots are immutable")
    _refused(db, "UPDATE devices SET snapshot_id = gen_random_uuid()", "snapshots are immutable")
    db.execute(text("UPDATE business_partners SET source_record_id = NULL"))  # needed by `purge`
    triggers = db.execute(
        text("SELECT tgrelid::regclass::text FROM pg_trigger WHERE tgname LIKE '%\\_immutable'")
    ).scalars()
    assert set(triggers) == {m.__tablename__ for m in ENTITY_MODELS.values()}


def test_nul_characters_in_free_text_are_a_client_error(client_for: Callable[..., ApiClient]) -> None:
    client = client_for(Role.ADMIN)
    body = {"username": "nul.user", "display_name": "a\x00b", "role": "auditor", "password": "x" * 12}
    response = client.post("/api/v1/users", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_only_uploads_may_send_large_bodies(anonymous: ApiClient) -> None:
    large = b"[" + b"{}," * 700_000 + b"{}]"
    response = anonymous.post(
        "/api/v1/auth/login", content=large, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    upload = anonymous.post("/api/v1/imports", files={"files": ("a.csv", large)})
    assert upload.status_code == 401, "the upload route keeps its own, larger limit"

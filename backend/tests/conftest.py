"""Shared fixtures. Integration tests run against a real PostgreSQL (never SQLite):

docker compose -f docker-compose.test.yml up -d --wait
TEST_DATABASE_URL=postgresql+psycopg://guardian:guardian-test@localhost:55432/guardian_test uv run pytest
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
os.environ["ENVIRONMENT"] = "test"
os.environ["JOB_MODE"] = "inline"
os.environ["AI_PROVIDER"] = "offline"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL or "postgresql+psycopg://unused:unused@localhost:1/unused"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from app.core.db import get_engine, session_scope  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.domain.enums import Role  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base, User  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
PASSWORD = "Test-Passwort-2026"  # gitleaks:allow - test value
_PASSWORD_HASH = hash_password(PASSWORD)  # hashing is slow on purpose, so do it once


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "db" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.integration)
            if TEST_DATABASE_URL is None:
                item.add_marker(pytest.mark.skip(reason="TEST_DATABASE_URL is not set"))


@pytest.fixture(scope="session")
def _schema() -> None:
    assert TEST_DATABASE_URL is not None
    # The application database is called "guardian"; test databases need a suffix.
    database = TEST_DATABASE_URL.rsplit("/", 1)[1]
    assert database.startswith("guardian_"), "refusing to wipe a database that is not a test database"
    with get_engine().begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(config, "head")


@pytest.fixture
def db(_schema: None) -> Iterator[Session]:
    """Empty database for each test. Commit data that the API under test should see."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with get_engine().begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with session_scope() as session:
        yield session


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def make(role: Role, username: str | None = None) -> User:
        name = username or role.value
        user = User(
            username=name,
            display_name=name.replace("_", " ").title(),
            role=role,
            password_hash=_PASSWORD_HASH,
        )
        db.add(user)
        db.commit()
        return user

    return make


class ApiClient(TestClient):
    """Test client that sends the CSRF token after `login`."""

    def login(self, username: str, password: str = PASSWORD) -> "ApiClient":
        response = self.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        self.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return self


@pytest.fixture
def anonymous(db: Session) -> Iterator[ApiClient]:
    with ApiClient(create_app()) as client:
        yield client


@pytest.fixture
def client_for(db: Session, make_user: Callable[..., User]) -> Iterator[Callable[..., ApiClient]]:
    """client_for(Role.REVIEWER) -> client logged in as a new user with that role."""
    clients: list[ApiClient] = []

    def make(role: Role, username: str | None = None) -> ApiClient:
        user = make_user(role, username)
        client = ApiClient(create_app())
        clients.append(client)
        return client.login(user.username)

    yield make
    for client in clients:
        client.close()


@pytest.fixture
def anyio_backend() -> Any:
    return "asyncio"

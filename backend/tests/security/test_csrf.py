import re
from collections.abc import Callable

import pytest
from app.domain.enums import Role
from app.main import create_app

from conftest import ApiClient

ID = "00000000-0000-0000-0000-000000000007"


def _changing_routes() -> list[tuple[str, str]]:
    return [
        (method.upper(), re.sub(r"\{[^}]+\}", ID, path))
        for path, operations in create_app().openapi()["paths"].items()
        for method in operations
        if method != "get" and path != "/api/v1/auth/login"
    ]


@pytest.mark.parametrize("token", [None, "", "falsch", "ü"])
def test_every_change_needs_the_csrf_token(client_for: Callable[..., ApiClient], token: str | None) -> None:
    client = client_for(Role.ADMIN)
    del client.headers["X-CSRF-Token"]
    headers = {} if token is None else {"X-CSRF-Token": token.encode("latin-1")}
    routes = _changing_routes()
    assert len(routes) > 20
    for method, url in routes:
        response = client.request(method, url, headers=headers)
        assert response.status_code == 403, (method, url)
        assert response.json()["error"]["code"] == "csrf_failed", (method, url)
    assert client.get("/api/v1/auth/me").status_code == 200, "reading needs no token"


def test_token_belongs_to_one_session(client_for: Callable[..., ApiClient]) -> None:
    first, second = client_for(Role.ADMIN), client_for(Role.REVIEWER)
    own = second.headers["X-CSRF-Token"]
    second.headers["X-CSRF-Token"] = first.headers["X-CSRF-Token"]
    assert second.post("/api/v1/auth/logout").status_code == 403
    second.headers["X-CSRF-Token"] = own
    assert second.post("/api/v1/auth/logout").status_code == 204


def test_token_changes_with_every_login(client_for: Callable[..., ApiClient]) -> None:
    client = client_for(Role.REVIEWER)
    old = client.headers["X-CSRF-Token"]
    client.login("reviewer")
    assert client.headers["X-CSRF-Token"] != old
    client.headers["X-CSRF-Token"] = old
    assert client.post("/api/v1/auth/logout").status_code == 403

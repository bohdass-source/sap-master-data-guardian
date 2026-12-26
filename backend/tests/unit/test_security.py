from app.core.security import (
    csrf_token_for,
    csrf_valid,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)


def test_password_hash_is_salted_argon2id() -> None:
    first, second = hash_password("Test-Passwort-2026"), hash_password("Test-Passwort-2026")
    assert first.startswith("$argon2id$")
    assert first != second
    assert verify_password("Test-Passwort-2026", first)
    assert not verify_password("test-passwort-2026", first)


def test_unknown_user_and_broken_hash_never_match() -> None:
    assert not verify_password("", None)
    assert not verify_password("x", "no hash at all")


def test_session_tokens_are_random_and_stored_as_hash() -> None:
    tokens = {new_session_token() for _ in range(100)}
    assert len(tokens) == 100
    assert all(len(t) >= 43 for t in tokens)  # 32 bytes
    token = tokens.pop()
    assert len(hash_token(token)) == 64
    assert token not in hash_token(token)


def test_csrf_token_is_bound_to_session_and_secret() -> None:
    token = csrf_token_for("session", "secret")
    assert csrf_valid("session", token, "secret")
    assert not csrf_valid("other", token, "secret")
    assert not csrf_valid("session", token, "other")
    assert not csrf_valid("session", None, "secret")
    assert not csrf_valid("session", "ü", "secret")

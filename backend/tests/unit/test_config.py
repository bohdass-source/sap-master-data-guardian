from typing import Any

import pytest
from app.core.config import DEV_SECRET, Settings
from pydantic import ValidationError

SECRET = "k" * 32
GOOD: dict[str, Any] = {"environment": "production", "secret_key": SECRET, "cookie_secure": True}


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("SECRET_KEY", "COOKIE_SECURE", "SEED_DEMO", "DEMO_PASSWORD", "ALLOWED_ORIGINS"):
        monkeypatch.delenv(name, raising=False)


def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_safe_production_settings_are_accepted() -> None:
    assert _settings(**GOOD).environment == "production"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"secret_key": DEV_SECRET}, "SECRET_KEY"),
        ({"secret_key": "short"}, "SECRET_KEY"),
        ({"secret_key": "change-me-to-a-long-random-value"}, "SECRET_KEY"),
        ({"cookie_secure": False}, "COOKIE_SECURE"),
        ({"seed_demo": True}, "demo users"),
        ({"demo_password": "Demo-Passwort-2026"}, "demo users"),
    ],
)
def test_unsafe_production_settings_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        _settings(**(GOOD | change))


def test_development_defaults_keep_data_local() -> None:
    settings = _settings(environment="development")
    assert settings.ai_provider == "offline"
    assert settings.ai_allow_external is False
    assert settings.seed_demo is False


def test_origins_are_read_as_a_comma_separated_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example, https://b.example,")
    assert _settings().allowed_origins == ["https://a.example", "https://b.example"]


def test_empty_variables_count_as_unset() -> None:
    """Compose passes DEMO_PASSWORD= on when the variable is missing."""
    settings = _settings(**GOOD, demo_password="", openai_api_key="", s4hana_token="", s4hana_config_path="")
    assert settings.demo_password is None
    assert settings.openai_api_key is None
    assert settings.s4hana_config_path is None


def test_secrets_are_not_printed() -> None:
    assert SECRET not in repr(_settings(**GOOD))


def test_start_up_errors_do_not_repeat_secrets() -> None:
    with pytest.raises(ValidationError) as error:
        _settings(**(GOOD | {"cookie_secure": False, "s4hana_token": "geheimes-token"}))
    assert "geheimes-token" not in str(error.value)
    assert "input_value" not in str(error.value)

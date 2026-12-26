"""Application settings, read from environment variables (see .env.example)."""

from functools import lru_cache
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.domain.enums import AIProvider

DEV_SECRET = "dev-only-secret-change-me"  # noqa: S105 - rejected in production below


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # start-up errors end up in logs and must not repeat secrets
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://guardian:guardian@localhost:5432/guardian"
    redis_url: str = "redis://localhost:6379/0"
    # "queue": Redis/RQ worker. "inline": run in the calling process (CLI, tests).
    job_mode: Literal["queue", "inline"] = "queue"
    job_timeout_seconds: int = 900

    secret_key: SecretStr = SecretStr(DEV_SECRET)
    session_ttl_minutes: int = 480
    cookie_secure: bool = False
    allowed_origins: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    login_max_failures: int = 5
    login_lock_minutes: int = 15

    seed_demo: bool = False
    demo_password: SecretStr | None = None

    max_upload_bytes: int = 10 * 1024 * 1024
    max_upload_files: int = 13
    max_rows_per_file: int = 50_000
    # Bounds the memory of one import: small files can describe very large, empty tables.
    max_cells_per_import: int = 5_000_000
    max_xlsx_uncompressed_bytes: int = 200 * 1024 * 1024
    report_retention_days: int = 90

    ai_provider: AIProvider = AIProvider.OFFLINE
    # Second, separate switch: without it no data leaves the local machine.
    ai_allow_external: bool = False
    ai_timeout_seconds: float = 60.0
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: SecretStr | None = None
    openai_model: str = ""

    semantic_matching_enabled: bool = False
    semantic_model: str = "paraphrase-multilingual-MiniLM-L12-v2"

    mock_sap_url: str = "http://localhost:8020"
    mock_sap_token: SecretStr = SecretStr("local-mock-token")
    # Path to a customer-specific JSON file; no standard SAP endpoint names are built in.
    s4hana_config_path: str | None = None
    s4hana_token: SecretStr | None = None

    @field_validator("demo_password", "openai_api_key", "s4hana_token", "s4hana_config_path", mode="before")
    @classmethod
    def _empty_means_unset(cls, value: object) -> object:
        # Compose passes unset variables on as empty strings.
        return None if value == "" else value

    @model_validator(mode="before")
    @classmethod
    def _split_origins(cls, data: dict[str, object]) -> dict[str, object]:
        raw = data.get("allowed_origins")
        if isinstance(raw, str):
            data["allowed_origins"] = [o.strip() for o in raw.split(",") if o.strip()]
        return data

    @model_validator(mode="after")
    def _guard_production(self) -> Self:
        if self.environment != "production":
            return self
        secret = self.secret_key.get_secret_value()
        problems = []
        if secret == DEV_SECRET or secret.startswith("change-me") or len(secret) < 32:
            problems.append("SECRET_KEY must be a private random value of at least 32 characters")
        if self.seed_demo or self.demo_password is not None:
            problems.append("demo users are not allowed (unset SEED_DEMO and DEMO_PASSWORD)")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        if problems:
            raise ValueError("Refusing to start in production: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

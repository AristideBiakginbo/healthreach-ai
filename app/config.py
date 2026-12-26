"""Application configuration loaded from environment variables or .env."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the HealthReach AI application."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "HealthReach AI"
    app_environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: str = "127.0.0.1"
    port: int = 8080
    reload: bool = False
    preferred_real_pilot_study_area_id: str | None = None
    agent_llm_base_url: str | None = None
    agent_llm_api_key: str | None = None
    agent_llm_model: str | None = None
    agent_llm_timeout_seconds: float = 20.0
    auth_database_path: str = "data/metadata/auth.sqlite3"
    auth_session_minutes: int = 480
    auth_idle_minutes: int = 60
    auth_cookie_name: str = "healthreach_session"
    auth_csrf_cookie_name: str = "healthreach_csrf"
    auth_allowed_origins: tuple[str, ...] = ()
    auth_bootstrap_token: str | None = None


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide application settings."""
    return Settings()

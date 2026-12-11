"""Application settings loaded from environment variables and .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from staffloop import __version__


class Settings(BaseSettings):
    """Runtime configuration. Secrets are never logged or written to the repo."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "StaffLoop"
    app_env: str = "dev"
    app_version: str = __version__
    secret_key: str = Field(default="dev-only-change-me", min_length=8)
    database_url: str = "postgresql+psycopg://staffloop:staffloop@localhost:5432/staffloop"
    demo_mode: bool = True
    offline: bool = False
    log_level: str = "INFO"
    business_timezone: str = "Europe/Chisinau"

    @property
    def is_prod(self) -> bool:
        """True for the production-like harness; demo defaults stay non-prod."""
        return self.app_env in {"prod", "prod_harness"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()

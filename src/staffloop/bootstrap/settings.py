"""Application settings loaded from environment variables and .env."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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
    secret_key: str = Field(default="dev-only-change-me", min_length=8)
    database_url: str = "postgresql+psycopg://staffloop:staffloop@localhost:5432/staffloop"
    demo_mode: bool = True
    offline: bool = False
    default_locale: Literal["ru", "ro", "en"] = "ru"
    strict_i18n: bool = False
    log_level: str = "INFO"
    log_format: Literal["json", "pretty"] = "json"
    git_sha: str = "unknown"
    build_time: str = "unknown"
    business_timezone: str = "Europe/Chisinau"
    documents_root: str = "var"
    templates_root: str = "."
    wait_page_url: str = ""

    # AI is optional. ``OFFLINE=1`` or ``LLM_PROVIDER=none`` keeps the deterministic
    # fallback; the application never calls out unless all four values are configured.
    llm_provider: Literal["none", "openai_compatible"] = "none"
    llm_base_url: str | None = None
    llm_model: str | None = None
    llm_api_key: SecretStr | None = None
    llm_timeout_seconds: float = Field(default=60, ge=1, le=120)
    llm_max_concurrency: int = Field(default=4, ge=1, le=16)
    # 0 = never log prompts/completions (default and CI).
    # 1 = metadata only (operation, provider, model, latency, outcome).
    # 2 = local debugging only; prompts/completions allowed, never in CI or shared logs.
    log_llm: int = 0

    @field_validator("log_llm", mode="before")
    @classmethod
    def _log_llm_level(cls, value: object) -> int:
        try:
            level = int(str(value))
        except TypeError, ValueError:
            return 0
        return level if level in {0, 1, 2} else 0

    @property
    def app_version(self) -> str:
        """Return the installed distribution version; never environment-overridable."""
        return __version__

    @property
    def environment(self) -> Literal["demo", "ai", "prod_harness"]:
        """Return the deployment profile exposed by the version endpoint."""
        if self.is_prod:
            return "prod_harness"
        if self.ai_enabled:
            return "ai"
        return "demo"

    @property
    def is_prod(self) -> bool:
        """True for the production-like harness; demo defaults stay non-prod."""
        return self.app_env in {"prod", "prod_harness"}

    @property
    def ai_enabled(self) -> bool:
        """True only when the provider and every credential are explicitly configured."""
        return (
            not self.offline
            and self.llm_provider == "openai_compatible"
            and bool(self.llm_base_url and self.llm_base_url.strip())
            and bool(self.llm_model and self.llm_model.strip())
            and self.llm_api_key is not None
        )

    @property
    def ai_status(self) -> str:
        """Stable status for ``/version`` and the UI banner."""
        return "enabled" if self.ai_enabled else "disabled"

    @model_validator(mode="after")
    def _require_production_secret(self) -> Settings:
        if self.is_prod and self.secret_key == "dev-only-change-me":
            raise ValueError("SECRET_KEY must be set when APP_ENV is prod or prod_harness")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings instance."""
    return Settings()

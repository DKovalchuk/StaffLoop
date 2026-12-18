"""Settings contract tests."""

from __future__ import annotations

from importlib.metadata import version

import pytest
from pydantic import ValidationError

from staffloop import __version__
from staffloop.bootstrap.settings import Settings


@pytest.mark.unit
def test_settings_defaults_are_demo_safe() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_env == "dev"
    assert settings.app_version == __version__ == version("staffloop")
    assert settings.environment == "demo"
    assert settings.build_time == "unknown"
    assert settings.demo_mode is True
    assert settings.offline is False
    assert settings.is_prod is False


@pytest.mark.unit
def test_app_version_cannot_be_overridden_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_VERSION", "9.9.9")

    settings = Settings(_env_file=None)

    assert settings.app_version == __version__
    assert settings.app_version != "9.9.9"


@pytest.mark.unit
def test_prod_harness_is_prod() -> None:
    settings = Settings(
        _env_file=None,
        app_env="prod_harness",
        secret_key="x" * 32,
        database_url="sqlite+pysqlite:///:memory:",
    )
    assert settings.is_prod is True


@pytest.mark.unit
def test_secret_key_has_minimum_length() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, secret_key="short")


@pytest.mark.unit
def test_production_refuses_the_development_secret_key() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, app_env="prod_harness")


@pytest.mark.unit
def test_ai_is_disabled_by_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.llm_provider == "none"
    assert settings.ai_enabled is False
    assert settings.ai_status == "disabled"
    assert settings.log_llm == 0


@pytest.mark.unit
def test_ai_is_enabled_only_with_an_explicit_provider_and_key() -> None:
    settings = Settings(
        _env_file=None,
        offline=False,
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example.invalid/v1",
        llm_model="test-model",
        llm_api_key="test-key",
    )
    assert settings.ai_enabled is True
    assert settings.environment == "ai"
    assert settings.ai_status == "enabled"
    assert settings.llm_api_key is not None
    assert settings.llm_api_key.get_secret_value() == "test-key"
    assert "test-key" not in repr(settings)


@pytest.mark.unit
def test_offline_keeps_ai_disabled_even_with_a_key() -> None:
    settings = Settings(
        _env_file=None,
        offline=True,
        llm_provider="openai_compatible",
        llm_base_url="https://llm.example.invalid/v1",
        llm_model="test-model",
        llm_api_key="test-key",
    )
    assert settings.ai_enabled is False


@pytest.mark.unit
def test_prod_harness_reports_the_prod_harness_environment() -> None:
    settings = Settings(
        _env_file=None,
        app_env="prod_harness",
        secret_key="x" * 32,
        database_url="sqlite+pysqlite:///:memory:",
    )

    assert settings.environment == "prod_harness"


@pytest.mark.unit
def test_log_llm_unknown_values_fall_back_to_zero() -> None:
    assert Settings(_env_file=None, log_llm=1).log_llm == 1
    assert Settings(_env_file=None, log_llm=2).log_llm == 2
    assert Settings(_env_file=None, log_llm=9).log_llm == 0
    assert Settings(_env_file=None, log_llm="metadata").log_llm == 0

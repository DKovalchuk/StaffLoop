"""Settings contract tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from staffloop.bootstrap.settings import Settings


@pytest.mark.unit
def test_settings_defaults_are_demo_safe() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_env == "dev"
    assert settings.demo_mode is True
    assert settings.offline is False
    assert settings.is_prod is False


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

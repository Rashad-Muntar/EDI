from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_defaults_valid_in_development() -> None:
    s = Settings(app_env="development")
    assert s.api_v1_prefix == "/api/v1"
    assert s.cors_origins_list == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert s.log_level == "INFO"


def test_settings_rejects_invalid_log_level() -> None:
    with pytest.raises(ValidationError):
        Settings(log_level="VERBOSE")


def test_settings_rejects_weak_secret_in_production() -> None:
    marker = "WEAK_CONFIG_KEY_MARKER"
    with pytest.raises(ValidationError) as failure:
        Settings(
            app_env="production",
            jwt_secret_key=marker,
            cookie_secure=True,
        )
    assert marker not in str(failure.value)


def test_settings_rejects_placeholder_secret_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="dev-only-insecure-secret-change-me-at-least-32-chars",
            cookie_secure=True,
        )


def test_settings_rejects_insecure_cookie_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret_key="a" * 48,
            cookie_secure=False,
        )


def test_settings_accepts_strong_production_config() -> None:
    s = Settings(
        app_env="production",
        jwt_secret_key="s" * 48,
        cookie_secure=True,
    )
    assert s.app_env == "production"

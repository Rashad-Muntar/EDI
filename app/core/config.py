from __future__ import annotations
from dotenv import load_dotenv
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
load_dotenv()
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
EMBEDDING_DIMENSIONS = 384
MAX_CHUNK_TOKENS = 254


class Settings(BaseSettings):
    """Externalized application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        hide_input_in_errors=True,
    )

    app_name: str = "Enterprise Document Intelligence Platform"
    app_env: Literal["development", "testing", "staging", "production"] = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    cors_origins: str = "*"

    database_url: str = "postgresql+asyncpg://edi:edi_dev_password_change_me@localhost:5432/edi"
    database_url_sync: str = (
        "postgresql+psycopg://edi:edi_dev_password_change_me@localhost:5432/edi"
    )

    valkey_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    jwt_secret_key: str = Field(
        default="dev-only-insecure-secret-change-me-at-least-32-chars",
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    refresh_token_ttl_days: int = Field(default=7, ge=1, le=90)
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    refresh_cookie_name: str = "edi_refresh_token"

    invitation_frontend_url: HttpUrl = HttpUrl("http://localhost:5173")
    invitation_smtp_host: str = "127.0.0.1"
    invitation_smtp_port: int = Field(default=1025, ge=1, le=65535)
    invitation_smtp_starttls: bool = False
    invitation_smtp_username: str | None = None
    invitation_smtp_password: SecretStr | None = None
    invitation_email_from: str = "invitations@edi.local"

    storage_backend: Literal["local", "s3", "supabase"] = "local"
    supabase_url: HttpUrl | None = None
    supabase_storage_bucket: str | None = None
    supabase_secret_key: SecretStr | None = None
    local_storage_path: str = "/data/storage"
    max_upload_size_mb: int = Field(default=25, ge=1, le=25)

    embedding_model: str = EMBEDDING_MODEL
    embedding_revision: str = EMBEDDING_REVISION
    embedding_cache_path: str | None = None
    chunk_size_tokens: int = Field(default=192, ge=1, le=MAX_CHUNK_TOKENS)
    chunk_overlap_tokens: int = Field(default=32, ge=0)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: Literal["llama3.2:3b"] = "llama3.2:3b"
    gemini_api_key: SecretStr | None = None
    generation_provider: Literal["ollama", "gemini"] = "ollama"

    health_check_timeout_seconds: float = Field(default=2.0, gt=0.1, le=10.0)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Unsupported log level: {value}")
        return level

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> Settings:
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be less than CHUNK_SIZE_TOKENS.")
        return self

    @model_validator(mode="after")
    def validate_secret_strength(self) -> Settings:
        if self.app_env in {"staging", "production"}:
            if len(self.jwt_secret_key) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be at least 32 characters in staging/production."
                )
            if "dev-only" in self.jwt_secret_key or "change-me" in self.jwt_secret_key:
                raise ValueError(
                    "JWT_SECRET_KEY must not use a placeholder value in staging/production."
                )
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in staging/production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()

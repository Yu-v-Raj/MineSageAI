"""Application configuration. All secrets come from the environment (or a local .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "MineSage AI"
    environment: str = Field(default="development", description="development | test | production")
    debug: bool = False

    database_url: str = "postgresql+psycopg://localhost:5432/minesage"

    # Auth
    jwt_secret: str = Field(default="", description="Required outside development/test")
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 12

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    # Uploads
    storage_dir: Path = BACKEND_DIR / "storage"
    max_upload_mb: int = 50

    # LLM
    llm_provider: str = "gemini"  # gemini | none
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    # Tried in order when the primary model is overloaded or rate-limited (503/429/timeouts).
    gemini_fallback_models: list[str] = ["gemini-3.7-flash", "gemini-3.5-flash", "gemini-3.5-flash-lite"]
    gemini_embedding_model: str = "gemini-embedding-001"
    embedding_dimensions: int = 768
    llm_timeout_seconds: int = 120
    llm_max_attempts: int = 3

    # Bootstrap admin (created on first start if no users exist)
    bootstrap_admin_email: str = ""
    bootstrap_admin_password: str = ""

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def effective_jwt_secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.is_production:
            raise RuntimeError("JWT_SECRET must be set in production")
        return "dev-only-insecure-secret-change-me"


@lru_cache
def get_settings() -> Settings:
    return Settings()

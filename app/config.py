"""Application configuration using pydantic-settings."""

from __future__ import annotations

from pathlib import Path
from functools import lru_cache

from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Central application settings, loaded from environment / .env file."""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    # ── LLM ──────────────────────────────────────────────────────────────
    groq_api_key: str = Field(default="", description="Groq API key")
    llm_model: str = Field(default="openai/gpt-oss-120b", description="Primary LLM model identifier")
    llm_temperature: float = Field(default=0.0, description="LLM temperature")
    llm_max_tokens: int = Field(default=4096, description="Max tokens per LLM response")
    llm_timeout: int = Field(default=30, description="LLM request timeout in seconds")

    # ── Platform Metadata DB (SQLite) ────────────────────────────────────
    sqlite_db_path: str = Field(default="data/platform.db", description="Path to SQLite metadata DB")

    # ── API ──────────────────────────────────────────────────────────────
    api_host: str = Field(default="0.0.0.0", description="API bind host")
    api_port: int = Field(default=8000, description="API bind port")
    api_debug: bool = Field(default=False, description="Enable debug mode")

    # ── Query Safety ─────────────────────────────────────────────────────
    query_timeout: int = Field(default=30, description="SQL query timeout in seconds")
    max_result_rows: int = Field(default=1000, description="Maximum rows returned per query")
    require_confirmation_for_destructive: bool = Field(
        default=True, description="Require confirmation for DELETE/UPDATE without WHERE"
    )

    @property
    def sqlite_url(self) -> str:
        """SQLAlchemy connection URL for the platform metadata DB."""
        return f"sqlite:///{self.sqlite_db_path}"

    @property
    def sqlite_path(self) -> Path:
        return Path(self.sqlite_db_path)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()

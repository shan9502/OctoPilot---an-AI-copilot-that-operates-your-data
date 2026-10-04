"""Application configuration using pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Central application settings, loaded from environment / .env file."""

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}

    @model_validator(mode="before")
    @classmethod
    def _handle_sqlite_path_alias(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "sqlite_path" in data and "sqlite_db_path" not in data:
                data["sqlite_db_path"] = str(data.pop("sqlite_path"))
        return data

    # ── LLM ──────────────────────────────────────────────────────────────
    groq_api_key: str = Field(default="", description="Groq API key")
    gemini_api_key: str = Field(default="", description="Google Gemini API key")
    llm_provider: str = Field(
        default="auto",
        description="LLM provider: 'auto', 'gemini', or 'groq'. If 'auto', inferred from model name or configured keys.",
    )
    llm_model: str = Field(
        default="gemini-3.8-flash",
        description="Primary LLM model identifier for SQL generation, response generation, and higher tasks",
    )
    decision_model: str = Field(
        default="",
        description="Model identifier for intent classification, tool selection, and routing decisions. Defaults to llm_model if empty.",
    )
    smaller_llm_model: str = Field(
        default="",
        description="Model identifier for lightweight tasks such as conversation summarization. Defaults to decision_model or llm_model if empty.",
    )
    llm_temperature: float = Field(default=0.0, description="LLM temperature")
    llm_max_tokens: int = Field(default=4096, description="Max tokens per LLM response")
    llm_timeout: int = Field(default=30, description="LLM request timeout in seconds")

    @field_validator("llm_model", "decision_model", "smaller_llm_model", "llm_provider", mode="before")
    @classmethod
    def _strip_strings(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip()
        return v

    @property
    def resolved_decision_model(self) -> str:
        """Resolve model name for decision-making (intent classification, tool selection)."""
        val = (self.decision_model or "").strip()
        return val if val else self.llm_model.strip()

    @property
    def resolved_smaller_llm_model(self) -> str:
        """Resolve model name for lightweight tasks like conversation summarization."""
        val = (self.smaller_llm_model or "").strip()
        if val:
            return val
        dec = (self.decision_model or "").strip()
        if dec:
            return dec
        return self.llm_model.strip()

    def resolve_provider_for_model(self, model_name: str) -> str:
        """Resolve LLM provider ('gemini' or 'groq') for a specific model name."""
        provider = self.llm_provider.lower().strip()
        if provider in ("gemini", "google"):
            return "gemini"
        if provider == "groq":
            return "groq"

        model_clean = model_name.lower().strip()
        if model_clean.startswith("gemini") or "gemini" in model_clean:
            return "gemini"
        if (
            "/" in model_clean
            or "qwen" in model_clean
            or "llama" in model_clean
            or "mixtral" in model_clean
            or "gpt-oss" in model_clean
            or "deepseek" in model_clean
        ):
            return "groq"
        if self.gemini_api_key and not self.groq_api_key:
            return "gemini"
        if self.groq_api_key and not self.gemini_api_key:
            return "groq"
        if self.gemini_api_key:
            return "gemini"
        return "groq"

    @property
    def resolved_llm_provider(self) -> str:
        """Resolve LLM provider ('gemini' or 'groq') from settings for the primary model."""
        return self.resolve_provider_for_model(self.llm_model)

    # ── Platform Metadata DB (SQLite) ────────────────────────────────────
    sqlite_db_path: str = Field(default="data/platform.db", description="Path to SQLite metadata DB")

    # ── API ──────────────────────────────────────────────────────────────
    api_host: str = Field(default="0.0.0.0", description="API bind host")
    api_port: int = Field(default=8000, description="API bind port")
    api_debug: bool = Field(default=False, description="Enable debug mode")

    # ── Query Safety ─────────────────────────────────────────────────────
    query_timeout: int = Field(default=30, description="SQL query timeout in seconds")
    max_result_rows: int = Field(default=50, description="Maximum rows returned per query (capped at 50)")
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

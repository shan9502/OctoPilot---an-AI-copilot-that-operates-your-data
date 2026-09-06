"""Application-wide exception hierarchy.

Every exception inherits from AppError so callers can catch broadly or narrowly.
"""

from __future__ import annotations


class AppError(Exception):
    """Base application error."""

    def __init__(self, message: str = "An unexpected error occurred", *, detail: str | None = None):
        self.message = message
        self.detail = detail
        super().__init__(message)


# ── Connection Errors ──────────────────────────────────────────────────────

class ConnectionError(AppError):
    """Failed to connect to a target database."""


class ConnectionNotFoundError(AppError):
    """Requested connection does not exist."""


# ── Schema Errors ──────────────────────────────────────────────────────────

class SchemaDiscoveryError(AppError):
    """Schema discovery failed."""


class SchemaNotFoundError(AppError):
    """No schema found for the given connection."""


class SchemaValidationError(AppError):
    """Schema failed validation."""


# ── SQL Errors ─────────────────────────────────────────────────────────────

class SQLValidationError(AppError):
    """Generated SQL failed validation."""


class SQLExecutionError(AppError):
    """SQL execution failed on the target database."""


class DangerousQueryError(AppError):
    """Query flagged as potentially destructive and requires confirmation."""


# ── LLM Errors ─────────────────────────────────────────────────────────────

class LLMError(AppError):
    """LLM provider returned an error or timed out."""


class LLMTimeoutError(LLMError):
    """LLM request timed out."""


# ── Execution Errors ───────────────────────────────────────────────────────

class ExecutionNotFoundError(AppError):
    """Requested execution record does not exist."""


class QueryTimeoutError(AppError):
    """Query execution exceeded the configured timeout."""

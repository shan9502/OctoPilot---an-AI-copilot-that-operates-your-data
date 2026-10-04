"""Abstract database connector interface.

Every concrete connector (PostgreSQL, MySQL, …) implements this contract.
The capability layer and agent tools interact **only** through this interface.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from app.connectors.normalization import normalize_row, normalize_rows, normalize_value
from app.schema.models import DatabaseSchema


@dataclass
class QueryResult:
    """Normalised query result returned by every connector."""

    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    raw_rows: list[dict[str, Any]] = field(default_factory=list)
    row_count: int = 0
    rows_affected: int = 0
    duration_ms: float = 0.0
    error: str | None = None

    def __post_init__(self) -> None:
        if not self.raw_rows and self.rows:
            self.raw_rows = [dict(r) for r in self.rows]
        if self.rows:
            self.rows = normalize_rows(self.rows)
        if not self.row_count and self.rows:
            self.row_count = len(self.rows)



class DatabaseConnector(ABC):
    """Abstract interface for all database connectors."""

    @abstractmethod
    def connect(self, connection_metadata: dict) -> None:
        """Establish a connection using the provided metadata."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close the connection and release resources."""

    @abstractmethod
    def test_connection(self) -> bool:
        """Return True if the connection is alive and usable."""

    @abstractmethod
    def discover_schema(self) -> DatabaseSchema:
        """Introspect the connected database and return a canonical schema."""

    @abstractmethod
    def execute(
        self,
        sql: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: int | None = None,
        max_rows: int | None = None,
    ) -> QueryResult:
        """Execute a SQL statement and return normalised results."""

    @abstractmethod
    def begin_transaction(self) -> None:
        """Start an explicit transaction."""

    @abstractmethod
    def commit(self) -> None:
        """Commit the current transaction."""

    @abstractmethod
    def rollback(self) -> None:
        """Rollback the current transaction."""

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """Whether the connector currently holds an active connection."""

    @property
    def dialect(self) -> str:
        """The SQL dialect used by this connector (e.g. postgres, mysql, sqlite, mssql, oracle)."""
        return "postgres"

    def compile_comparison(
        self,
        column: str,
        value: Any,
        operator: str = "EQUALS",
        semantics: str = "CASE_INSENSITIVE",
        collation: str | None = None,
        entity_pk: str | int | None = None,
    ) -> str:
        """Compile a semantic comparison into dialect-specific SQL."""
        from app.capabilities.comparison import compile_comparison
        return compile_comparison(
            column=column,
            value=value,
            operator=operator,
            semantics=semantics,
            dialect=self.dialect,
            collation=collation,
            entity_pk=entity_pk,
        )

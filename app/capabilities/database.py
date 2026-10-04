"""Database capability — query execution and CRUD through the connector layer."""

from __future__ import annotations

import time
from typing import Any

from app.connectors.base import DatabaseConnector
from app.logging import get_logger
from app.storage.repositories import ExecutionRepository

logger = get_logger(__name__)


class DatabaseCapability:
    """High-level database operations: execute queries and record results."""

    def __init__(
        self,
        execution_repo: ExecutionRepository,
        *,
        query_timeout: int = 30,
        max_result_rows: int = 50,
        require_confirmation: bool = True,
    ) -> None:
        self._repo = execution_repo
        self._timeout = query_timeout
        self._max_rows = min(max_result_rows, 50)
        self._require_confirmation = require_confirmation

    def execute_query(
        self,
        connector: DatabaseConnector,
        connection_id: str,
        sql: str,
        *,
        user_request: str | None = None,
        confirmed: bool = False,
    ) -> dict[str, Any]:
        """Execute a SQL statement, record the execution, and return results.

        Returns a dict with: execution_id, status, columns, rows, rows_affected,
        has_more, pagination, duration_ms, error.
        """
        # Create execution record
        execution = self._repo.create(
            connection_id=connection_id,
            user_request=user_request,
            generated_sql=sql,
        )

        start = time.perf_counter()
        try:
            result = connector.execute(
                sql,
                timeout=self._timeout,
                max_rows=self._max_rows,
            )
            duration_ms = (time.perf_counter() - start) * 1000

            try:
                self._repo.complete(
                    execution.id,
                    status="success",
                    rows_affected=result.rows_affected,
                    result_json=result.rows if result.rows else None,
                    duration_ms=duration_ms,
                )
            except Exception as repo_exc:
                logger.warning(
                    "Failed to record completion in execution repo for %s: %s",
                    execution.id,
                    repo_exc,
                )

            raw_rows = getattr(result, "raw_rows", result.rows)
            has_more = len(result.rows) >= self._max_rows
            return {
                "execution_id": execution.id,
                "status": "success",
                "columns": result.columns,
                "rows": result.rows,
                "raw_rows": raw_rows,
                "row_count": result.row_count,
                "rows_affected": result.rows_affected,
                "has_more": has_more,
                "pagination": {
                    "limit": self._max_rows,
                    "count": len(result.rows),
                    "has_more": has_more,
                },
                "duration_ms": round(duration_ms, 2),
            }

        except Exception as exc:
            duration_ms = (time.perf_counter() - start) * 1000
            try:
                self._repo.complete(
                    execution.id,
                    status="error",
                    duration_ms=duration_ms,
                    error=str(exc),
                )
            except Exception as repo_exc:
                logger.warning(
                    "Failed to record error in execution repo for %s: %s",
                    execution.id,
                    repo_exc,
                )
            return {
                "execution_id": execution.id,
                "status": "error",
                "error": str(exc),
                "duration_ms": round(duration_ms, 2),
            }

    def execute_with_verification(
        self,
        connector: DatabaseConnector,
        connection_id: str,
        sql: str,
        *,
        user_request: str | None = None,
        verification_sql: str | None = None,
    ) -> dict[str, Any]:
        """Execute a write operation, then optionally verify with a follow-up SELECT."""
        result = self.execute_query(
            connector,
            connection_id,
            sql,
            user_request=user_request,
        )

        if result["status"] == "success" and verification_sql:
            verification = self.execute_query(
                connector,
                connection_id,
                verification_sql,
            )
            result["verification"] = verification

        return result

    def compile_comparison(
        self,
        connector: DatabaseConnector,
        comparison: Any,
    ) -> str:
        """Compile a semantic comparison into dialect-specific SQL using connector's dialect."""
        from app.capabilities.comparison import DialectComparisonCompiler, SemanticComparison
        if isinstance(comparison, dict):
            comp = SemanticComparison.from_dict(comparison)
        elif isinstance(comparison, SemanticComparison):
            comp = comparison
        else:
            raise TypeError(f"Expected SemanticComparison or dict, got {type(comparison)}")
        return DialectComparisonCompiler.compile(comp, dialect=connector.dialect)


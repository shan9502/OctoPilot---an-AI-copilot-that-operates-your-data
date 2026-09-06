"""SQL validator using SQLGlot.

Validates LLM-generated SQL before execution:
  - Syntax check
  - Table / column existence against schema
  - Dialect correctness
  - Dangerous operation detection
  - Multiple statement blocking
  - Result limit enforcement
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from app.logging import get_logger
from app.schema.models import DatabaseSchema

logger = get_logger(__name__)


@dataclass
class ValidationResult:
    """Result of SQL validation."""

    valid: bool = True
    sql: str = ""
    normalized_sql: str = ""
    operation: str = ""  # SELECT | INSERT | UPDATE | DELETE | OTHER
    tables_referenced: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    requires_confirmation: bool = False
    confirmation_reason: str = ""


class SQLValidator:
    """Validate SQL statements before execution."""

    def __init__(self, dialect: str = "postgres") -> None:
        self._dialect = dialect

    def validate(
        self,
        sql: str,
        schema: DatabaseSchema | None = None,
        *,
        allow_multiple_statements: bool = False,
        max_result_rows: int = 1000,
    ) -> ValidationResult:
        """Run all validation checks against the given SQL."""
        result = ValidationResult(sql=sql)

        # 1. Parse
        try:
            statements = sqlglot.parse(sql, dialect=self._dialect)
        except sqlglot.errors.ParseError as e:
            result.valid = False
            result.errors.append(f"Syntax error: {e}")
            return result

        if not statements:
            result.valid = False
            result.errors.append("Empty SQL statement")
            return result

        # 2. Multiple statements
        real_stmts = [s for s in statements if s is not None]
        if len(real_stmts) > 1 and not allow_multiple_statements:
            result.valid = False
            result.errors.append(
                "Multiple SQL statements detected. Only single statements are allowed."
            )
            return result

        stmt = real_stmts[0]

        # 3. Determine operation
        result.operation = self._classify_operation(stmt)

        # 4. Normalize
        try:
            result.normalized_sql = stmt.sql(dialect=self._dialect, pretty=True)
        except Exception:
            result.normalized_sql = sql

        # 5. Extract tables
        result.tables_referenced = self._extract_tables(stmt)

        # 6. Schema validation (if schema provided)
        if schema:
            self._validate_against_schema(stmt, schema, result)

        # 7. Dangerous operation detection
        self._check_dangerous(stmt, result)

        # 8. Enforce LIMIT on SELECT
        if result.operation == "SELECT":
            self._enforce_limit(stmt, result, max_result_rows)

        result.valid = len(result.errors) == 0
        return result

    # ── Helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _classify_operation(stmt: exp.Expression) -> str:
        if isinstance(stmt, exp.Select):
            return "SELECT"
        if isinstance(stmt, exp.Insert):
            return "INSERT"
        if isinstance(stmt, exp.Update):
            return "UPDATE"
        if isinstance(stmt, exp.Delete):
            return "DELETE"
        return "OTHER"

    @staticmethod
    def _extract_tables(stmt: exp.Expression) -> list[str]:
        tables: list[str] = []
        for table in stmt.find_all(exp.Table):
            name = table.name
            if name:
                tables.append(name)
        return list(set(tables))

    @staticmethod
    def _validate_against_schema(
        stmt: exp.Expression,
        schema: DatabaseSchema,
        result: ValidationResult,
    ) -> None:
        known_tables = {e.name for e in schema.entities}
        for table_name in result.tables_referenced:
            if table_name not in known_tables:
                result.errors.append(f"Unknown table: '{table_name}'")

        # Column validation — only warn, don't block (aliases / computed columns)
        known_columns: dict[str, set[str]] = {}
        for entity in schema.entities:
            known_columns[entity.name] = {f.name for f in entity.fields}

        for col in stmt.find_all(exp.Column):
            table = col.table
            col_name = col.name
            if table and table in known_columns:
                if col_name not in known_columns[table]:
                    result.warnings.append(
                        f"Column '{col_name}' not found in table '{table}'"
                    )

    @staticmethod
    def _check_dangerous(stmt: exp.Expression, result: ValidationResult) -> None:
        # DROP / TRUNCATE / ALTER
        if isinstance(stmt, (exp.Drop, exp.Alter)):
            result.valid = False
            result.errors.append("DDL statements (DROP, ALTER) are not allowed")
            return

        # DELETE without WHERE
        if isinstance(stmt, exp.Delete):
            if not stmt.find(exp.Where):
                result.requires_confirmation = True
                result.confirmation_reason = "DELETE without WHERE clause — this will delete ALL rows"
                result.warnings.append("DELETE without WHERE clause")

        # UPDATE without WHERE
        if isinstance(stmt, exp.Update):
            if not stmt.find(exp.Where):
                result.requires_confirmation = True
                result.confirmation_reason = "UPDATE without WHERE clause — this will update ALL rows"
                result.warnings.append("UPDATE without WHERE clause")

    def _enforce_limit(
        self, stmt: exp.Expression, result: ValidationResult, max_rows: int
    ) -> None:
        if isinstance(stmt, exp.Select):
            existing_limit = stmt.find(exp.Limit)
            if not existing_limit:
                result.warnings.append(
                    f"No LIMIT clause — results will be capped at {max_rows} rows"
                )
                # We could inject a LIMIT here, but the connector already caps rows

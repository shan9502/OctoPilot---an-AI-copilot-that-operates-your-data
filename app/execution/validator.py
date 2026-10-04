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

import re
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

    def __init__(
        self,
        dialect: str = "postgres",
        reject_overlapping_mutations: bool = True,
    ) -> None:
        self._dialect = dialect
        self.reject_overlapping_mutations = reject_overlapping_mutations

    def validate(
        self,
        sql: str,
        schema: DatabaseSchema | None = None,
        *,
        allow_multiple_statements: bool = False,
        max_result_rows: int = 1000,
        reject_overlapping_mutations: bool | None = None,
    ) -> ValidationResult:
        """Run all validation checks against the given SQL."""
        result = ValidationResult(sql=sql)

        # 0. Pre-parse check for PostgreSQL DO blocks and procedural code
        stripped_sql = re.sub(r"--.*?$|/\*.*?\*/", "", sql, flags=re.DOTALL | re.MULTILINE).strip()
        if (
            re.match(r"^DO\b", stripped_sql, re.IGNORECASE)
            or re.search(r"\bDO\s*(\$\$|\$[a-zA-Z0-9_]*\$|\bLANGUAGE\b)", stripped_sql, re.IGNORECASE)
            or re.match(r"^DECLARE\b", stripped_sql, re.IGNORECASE)
        ):
            result.valid = False
            result.operation = "COMMAND"
            result.errors.append(
                "Procedural PL/pgSQL blocks (DO $$ ... $$) are not allowed. "
                "Please generate standard declarative CRUD SQL statements (SELECT, INSERT, UPDATE, DELETE)."
            )
            return result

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

        # 7. Dangerous operation detection (including modifying branches in CTEs)
        self._check_dangerous(stmt, result)

        # 8. Detect overlapping mutation targets across CTE branches
        self._check_overlapping_mutations(
            stmt,
            result,
            reject=self.reject_overlapping_mutations if reject_overlapping_mutations is None else reject_overlapping_mutations,
        )

        # 9. Reject procedural or non-CRUD operations
        if result.operation in {"COMMAND", "OTHER"} or isinstance(stmt, exp.Command):
            result.valid = False
            cmd_name = getattr(stmt, "this", result.operation)
            if not any("DDL" in e for e in result.errors):
                result.errors.append(
                    f"Statement type '{cmd_name}' is not allowed. "
                    "Only standard declarative CRUD SQL statements (SELECT, INSERT, UPDATE, DELETE) are permitted."
                )

        # 10. Enforce LIMIT on SELECT
        if result.operation == "SELECT":
            self._enforce_limit(stmt, result, max_result_rows)

        result.valid = len(result.errors) == 0
        return result

    # ── Helpers ────────────────────────────────────────────────────────

    @staticmethod
    def _classify_operation(stmt: exp.Expression) -> str:
        if isinstance(stmt, exp.Select):
            has_update = bool(stmt.find(exp.Update))
            has_delete = bool(stmt.find(exp.Delete))
            has_insert = bool(stmt.find(exp.Insert))
            if has_update or has_delete or has_insert:
                if has_update and not has_delete and not has_insert:
                    return "UPDATE"
                if has_delete and not has_update and not has_insert:
                    return "DELETE"
                if has_insert and not has_update and not has_delete:
                    return "INSERT"
                return "CTE"
            return "SELECT"
        if isinstance(stmt, exp.Insert):
            return "INSERT"
        if isinstance(stmt, exp.Update):
            return "UPDATE"
        if isinstance(stmt, exp.Delete):
            return "DELETE"
        if isinstance(stmt, exp.Command):
            return "COMMAND"
        return "OTHER"

    @staticmethod
    def _extract_tables(stmt: exp.Expression) -> list[str]:
        cte_aliases = {
            cte.alias.strip('"').lower()
            for cte in stmt.find_all(exp.CTE)
            if cte.alias
        }
        tables: list[str] = []
        for table in stmt.find_all(exp.Table):
            name = table.name
            if name and name.strip('"').lower() not in cte_aliases:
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

        # DELETE without WHERE (including inside CTEs)
        for d in stmt.find_all(exp.Delete):
            if not d.find(exp.Where):
                result.requires_confirmation = True
                result.confirmation_reason = "DELETE without WHERE clause — this will delete ALL rows"
                result.warnings.append("DELETE without WHERE clause")

        # UPDATE without WHERE (including inside CTEs)
        for u in stmt.find_all(exp.Update):
            if not u.find(exp.Where):
                result.requires_confirmation = True
                result.confirmation_reason = "UPDATE without WHERE clause — this will update ALL rows"
                result.warnings.append("UPDATE without WHERE clause")

    def _check_overlapping_mutations(
        self,
        stmt: exp.Expression,
        result: ValidationResult,
        *,
        reject: bool = True,
    ) -> None:
        """Detect multiple modifying operations (UPDATE, DELETE) targeting the same table with overlapping rows."""
        modifying_nodes: list[exp.Update | exp.Delete] = list(stmt.find_all(exp.Update, exp.Delete))
        if len(modifying_nodes) < 2:
            return

        by_table: dict[str, list[exp.Update | exp.Delete]] = {}
        for node in modifying_nodes:
            tbl_name = ""
            if node.this:
                tbl_name = node.this.sql(dialect=self._dialect).lower().strip('"').split(".")[-1]
            if tbl_name:
                by_table.setdefault(tbl_name, []).append(node)

        for table, nodes in by_table.items():
            if len(nodes) < 2:
                continue

            for i in range(len(nodes)):
                for j in range(i + 1, len(nodes)):
                    n1, n2 = nodes[i], nodes[j]
                    op1 = "UPDATE" if isinstance(n1, exp.Update) else "DELETE"
                    op2 = "UPDATE" if isinstance(n2, exp.Update) else "DELETE"

                    w1 = n1.find(exp.Where)
                    w2 = n2.find(exp.Where)

                    s1 = w1.sql(dialect=self._dialect).strip().lower() if w1 else ""
                    s2 = w2.sql(dialect=self._dialect).strip().lower() if w2 else ""

                    is_identical = (s1 == s2)
                    is_unconstrained_overlap = (not s1 or not s2)

                    if is_identical or is_unconstrained_overlap:
                        pred_desc = s1 or s2 or "all rows"
                        msg = (
                            f"Conflicting CTE mutation branches detected on table '{table}': "
                            f"Multiple concurrent operations ({op1}, {op2}) target overlapping rows ({pred_desc}). "
                            f"In PostgreSQL, modifying the same row multiple times in a single statement is prohibited."
                        )
                        if reject:
                            result.valid = False
                            result.errors.append(msg)
                        else:
                            result.requires_confirmation = True
                            result.confirmation_reason = msg
                            result.warnings.append(msg)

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

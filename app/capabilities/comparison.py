"""Database-agnostic comparison semantics layer.

Provides a unified semantic abstraction for string and entity comparisons across different
database engines (PostgreSQL, MySQL, SQLite, SQL Server, Oracle) without hardcoding
engine-specific functions (like LOWER()) into high-level agent logic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any


class ComparisonSemantics(str, Enum):
    """Semantic comparison intent for text and entity queries."""

    EXACT = "EXACT"  # Strict case-sensitive and accent-sensitive comparison
    CASE_INSENSITIVE = "CASE_INSENSITIVE"  # Case-insensitive, accent-sensitive
    ACCENT_INSENSITIVE = "ACCENT_INSENSITIVE"  # Both case-insensitive and accent/diacritic-insensitive
    CONTAINS = "CONTAINS"  # Substring match
    STARTS_WITH = "STARTS_WITH"  # Prefix match
    ENDS_WITH = "ENDS_WITH"  # Suffix match


class ComparisonOperator(str, Enum):
    """Relational comparison operator."""

    EQUALS = "EQUALS"
    NOT_EQUALS = "NOT_EQUALS"
    CONTAINS = "CONTAINS"
    STARTS_WITH = "STARTS_WITH"
    ENDS_WITH = "ENDS_WITH"
    IN = "IN"


@dataclass
class SemanticComparison:
    """Specification of a semantic predicate before dialect compilation."""

    column: str
    operator: str = ComparisonOperator.EQUALS.value
    value: Any = None
    comparison_semantics: str = ComparisonSemantics.CASE_INSENSITIVE.value
    collation: str | None = None
    entity_pk: str | int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "column": self.column,
            "operator": self.operator,
            "value": self.value,
            "comparison_semantics": self.comparison_semantics,
            "collation": self.collation,
            "entity_pk": self.entity_pk,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SemanticComparison:
        return cls(
            column=data.get("column", ""),
            operator=data.get("operator", ComparisonOperator.EQUALS.value),
            value=data.get("value"),
            comparison_semantics=data.get(
                "comparison_semantics",
                ComparisonSemantics.CASE_INSENSITIVE.value,
            ),
            collation=data.get("collation"),
            entity_pk=data.get("entity_pk"),
        )


def escape_sql_literal(val: Any) -> str:
    """Escape single quotes in a string literal for standard SQL embedding."""
    if val is None:
        return "NULL"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    s = str(val)
    return s.replace("'", "''")


def escape_like_pattern(val: str) -> str:
    """Escape LIKE wildcards (%, _) and backslashes in literal search strings."""
    return (
        val.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
        .replace("'", "''")
    )


def escape_glob_pattern(val: str) -> str:
    """Escape GLOB wildcards (*, ?, [, ]) for SQLite GLOB expressions."""
    # In SQLite GLOB, [ needs escaping as [[]
    res = []
    for char in str(val):
        if char in ("*", "?", "[", "]"):
            res.append(f"[{char}]")
        else:
            res.append(char)
    return "".join(res).replace("'", "''")


def escape_regex_pattern(val: str) -> str:
    """Escape special regular expression characters for Oracle REGEXP_LIKE."""
    return re.escape(str(val)).replace("'", "''")


class DialectComparisonCompiler:
    """Compiles semantic comparisons into engine-specific SQL expressions.

    Tailors SQL generation according to dialect-specific default collations,
    Unicode case-folding capabilities, and collation syntax.
    """

    @classmethod
    def compile(
        cls,
        comparison: SemanticComparison,
        dialect: str = "postgres",
    ) -> str:
        dialect_clean = dialect.strip().lower() if dialect else "postgres"
        if dialect_clean in ("postgres", "postgresql", "pg"):
            return cls._compile_postgres(comparison)
        elif dialect_clean in ("mysql", "mariadb"):
            return cls._compile_mysql(comparison)
        elif dialect_clean in ("sqlite", "sqlite3"):
            return cls._compile_sqlite(comparison)
        elif dialect_clean in ("mssql", "sqlserver", "tsql"):
            return cls._compile_mssql(comparison)
        elif dialect_clean in ("oracle", "ora"):
            return cls._compile_oracle(comparison)
        else:
            return cls._compile_standard(comparison)

    # ── 1. PostgreSQL ──────────────────────────────────────────────────
    @classmethod
    def _compile_postgres(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"

        op = c.operator.upper()
        sem = c.comparison_semantics.upper()
        val = c.value

        if val is None:
            return f"{col} IS NOT NULL" if op == "NOT_EQUALS" else f"{col} IS NULL"

        if op == "IN" and isinstance(val, (list, tuple, set)):
            return cls._compile_in_postgres(col, list(val), sem, c.collation)

        # EXACT (PostgreSQL default = is case-sensitive)
        if sem == ComparisonSemantics.EXACT.value:
            if op == "EQUALS":
                return f"{col} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} != '{escape_sql_literal(val)}'"
            if op in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") or sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH"):
                pat = cls._build_pattern(op if op != "EQUALS" else sem, val)
                return f"{col} LIKE '{pat}'"
            return f"{col} = '{escape_sql_literal(val)}'"

        # ACCENT_INSENSITIVE (uses unaccent() or collation)
        if sem == ComparisonSemantics.ACCENT_INSENSITIVE.value:
            if c.collation:
                return f"{col} = '{escape_sql_literal(val)}' COLLATE \"{c.collation}\""
            if op == "EQUALS":
                return f"unaccent({col}) ILIKE unaccent('{escape_like_pattern(str(val))}')"
            if op == "NOT_EQUALS":
                return f"unaccent({col}) NOT ILIKE unaccent('{escape_like_pattern(str(val))}')"
            if op == "CONTAINS":
                return f"unaccent({col}) ILIKE '%' || unaccent('{escape_like_pattern(str(val))}') || '%'"
            if op == "STARTS_WITH":
                return f"unaccent({col}) ILIKE unaccent('{escape_like_pattern(str(val))}') || '%'"
            if op == "ENDS_WITH":
                return f"unaccent({col}) ILIKE '%' || unaccent('{escape_like_pattern(str(val))}')"
            return f"unaccent({col}) ILIKE unaccent('{escape_like_pattern(str(val))}')"

        # CASE_INSENSITIVE / CONTAINS / STARTS_WITH / ENDS_WITH
        effective_op = sem if sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") else op
        if c.collation:
            return f"{col} = '{escape_sql_literal(val)}' COLLATE \"{c.collation}\""

        if effective_op == "EQUALS":
            return f"{col} ILIKE '{escape_like_pattern(str(val))}'"
        if effective_op == "NOT_EQUALS":
            return f"{col} NOT ILIKE '{escape_like_pattern(str(val))}'"
        if effective_op == "CONTAINS":
            return f"{col} ILIKE '%{escape_like_pattern(str(val))}%'"
        if effective_op == "STARTS_WITH":
            return f"{col} ILIKE '{escape_like_pattern(str(val))}%'"
        if effective_op == "ENDS_WITH":
            return f"{col} ILIKE '%{escape_like_pattern(str(val))}'"

        return f"{col} ILIKE '{escape_like_pattern(str(val))}'"

    @classmethod
    def _compile_in_postgres(cls, col: str, vals: list[Any], sem: str, collation: str | None) -> str:
        if sem == ComparisonSemantics.EXACT.value:
            formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in vals)
            return f"{col} IN ({formatted})"
        formatted_lower = ", ".join(f"'{escape_sql_literal(str(v).lower())}'" for v in vals)
        return f"LOWER({col}) IN ({formatted_lower})"

    # ── 2. MySQL ───────────────────────────────────────────────────────
    @classmethod
    def _compile_mysql(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"

        op = c.operator.upper()
        sem = c.comparison_semantics.upper()
        val = c.value

        if val is None:
            return f"{col} IS NOT NULL" if op == "NOT_EQUALS" else f"{col} IS NULL"

        if op == "IN" and isinstance(val, (list, tuple, set)):
            if sem == ComparisonSemantics.EXACT.value:
                formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in val)
                return f"{col} COLLATE utf8mb4_bin IN ({formatted})"
            formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in val)
            return f"{col} IN ({formatted})"

        # EXACT: In MySQL, default string comparison is case-insensitive, so EXACT requires COLLATE utf8mb4_bin
        if sem == ComparisonSemantics.EXACT.value:
            if op == "EQUALS":
                return f"{col} COLLATE utf8mb4_bin = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} COLLATE utf8mb4_bin != '{escape_sql_literal(val)}'"
            pat = cls._build_pattern(op if op != "EQUALS" else sem, val)
            return f"{col} COLLATE utf8mb4_bin LIKE '{pat}'"

        # ACCENT_INSENSITIVE (MySQL utf8mb4_0900_ai_ci or utf8mb4_unicode_ci)
        if sem == ComparisonSemantics.ACCENT_INSENSITIVE.value:
            collat = c.collation or "utf8mb4_0900_ai_ci"
            if op == "EQUALS":
                return f"{col} COLLATE {collat} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} COLLATE {collat} != '{escape_sql_literal(val)}'"
            pat = cls._build_pattern(op, val)
            return f"{col} COLLATE {collat} LIKE '{pat}'"

        # CASE_INSENSITIVE / CONTAINS / STARTS_WITH / ENDS_WITH
        # MySQL is case-insensitive by default under _ci collations
        effective_op = sem if sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") else op
        collat_suffix = f" COLLATE {c.collation}" if c.collation else ""

        if effective_op == "EQUALS":
            return f"{col}{collat_suffix} = '{escape_sql_literal(val)}'"
        if effective_op == "NOT_EQUALS":
            return f"{col}{collat_suffix} != '{escape_sql_literal(val)}'"
        if effective_op == "CONTAINS":
            return f"{col}{collat_suffix} LIKE '%{escape_like_pattern(str(val))}%'"
        if effective_op == "STARTS_WITH":
            return f"{col}{collat_suffix} LIKE '{escape_like_pattern(str(val))}%'"
        if effective_op == "ENDS_WITH":
            return f"{col}{collat_suffix} LIKE '%{escape_like_pattern(str(val))}'"

        return f"{col}{collat_suffix} = '{escape_sql_literal(val)}'"

    # ── 3. SQLite ──────────────────────────────────────────────────────
    @classmethod
    def _compile_sqlite(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"

        op = c.operator.upper()
        sem = c.comparison_semantics.upper()
        val = c.value

        if val is None:
            return f"{col} IS NOT NULL" if op == "NOT_EQUALS" else f"{col} IS NULL"

        if op == "IN" and isinstance(val, (list, tuple, set)):
            formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in val)
            if sem == ComparisonSemantics.EXACT.value:
                return f"{col} IN ({formatted})"
            return f"{col} COLLATE NOCASE IN ({formatted})"

        # EXACT: In SQLite, = is case-sensitive for text
        if sem == ComparisonSemantics.EXACT.value:
            if op == "EQUALS":
                return f"{col} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} != '{escape_sql_literal(val)}'"
            if op == "CONTAINS":
                return f"INSTR({col}, '{escape_sql_literal(val)}') > 0"
            if op == "STARTS_WITH":
                return f"{col} GLOB '{escape_glob_pattern(str(val))}*'"
            if op == "ENDS_WITH":
                return f"{col} GLOB '*{escape_glob_pattern(str(val))}'"
            return f"{col} = '{escape_sql_literal(val)}'"

        # CASE_INSENSITIVE / ACCENT_INSENSITIVE (SQLite uses COLLATE NOCASE or LIKE)
        effective_op = sem if sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") else op

        if effective_op == "EQUALS":
            return f"{col} = '{escape_sql_literal(val)}' COLLATE NOCASE"
        if effective_op == "NOT_EQUALS":
            return f"{col} != '{escape_sql_literal(val)}' COLLATE NOCASE"
        if effective_op == "CONTAINS":
            return f"{col} LIKE '%{escape_like_pattern(str(val))}%'"
        if effective_op == "STARTS_WITH":
            return f"{col} LIKE '{escape_like_pattern(str(val))}%'"
        if effective_op == "ENDS_WITH":
            return f"{col} LIKE '%{escape_like_pattern(str(val))}'"

        return f"{col} = '{escape_sql_literal(val)}' COLLATE NOCASE"

    # ── 4. Microsoft SQL Server (T-SQL) ────────────────────────────────
    @classmethod
    def _compile_mssql(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"

        op = c.operator.upper()
        sem = c.comparison_semantics.upper()
        val = c.value

        if val is None:
            return f"{col} IS NOT NULL" if op == "NOT_EQUALS" else f"{col} IS NULL"

        if op == "IN" and isinstance(val, (list, tuple, set)):
            formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in val)
            if sem == ComparisonSemantics.EXACT.value:
                return f"{col} COLLATE Latin1_General_CS_AS IN ({formatted})"
            return f"{col} COLLATE Latin1_General_CI_AS IN ({formatted})"

        # EXACT: SQL Server default is CI_AS, so EXACT requires COLLATE Latin1_General_CS_AS
        if sem == ComparisonSemantics.EXACT.value:
            collat = c.collation or "Latin1_General_CS_AS"
            if op == "EQUALS":
                return f"{col} COLLATE {collat} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} COLLATE {collat} != '{escape_sql_literal(val)}'"
            pat = cls._build_pattern(op if op != "EQUALS" else sem, val)
            return f"{col} COLLATE {collat} LIKE '{pat}'"

        # ACCENT_INSENSITIVE (Latin1_General_CI_AI)
        if sem == ComparisonSemantics.ACCENT_INSENSITIVE.value:
            collat = c.collation or "Latin1_General_CI_AI"
            if op == "EQUALS":
                return f"{col} COLLATE {collat} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} COLLATE {collat} != '{escape_sql_literal(val)}'"
            pat = cls._build_pattern(op if op != "EQUALS" else sem, val)
            return f"{col} COLLATE {collat} LIKE '{pat}'"

        # CASE_INSENSITIVE
        collat = c.collation or "Latin1_General_CI_AS"
        effective_op = sem if sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") else op

        if effective_op == "EQUALS":
            return f"{col} COLLATE {collat} = '{escape_sql_literal(val)}'"
        if effective_op == "NOT_EQUALS":
            return f"{col} COLLATE {collat} != '{escape_sql_literal(val)}'"
        if effective_op == "CONTAINS":
            return f"{col} COLLATE {collat} LIKE '%{escape_like_pattern(str(val))}%'"
        if effective_op == "STARTS_WITH":
            return f"{col} COLLATE {collat} LIKE '{escape_like_pattern(str(val))}%'"
        if effective_op == "ENDS_WITH":
            return f"{col} COLLATE {collat} LIKE '%{escape_like_pattern(str(val))}'"

        return f"{col} COLLATE {collat} = '{escape_sql_literal(val)}'"

    # ── 5. Oracle ──────────────────────────────────────────────────────
    @classmethod
    def _compile_oracle(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"

        op = c.operator.upper()
        sem = c.comparison_semantics.upper()
        val = c.value

        if val is None:
            return f"{col} IS NOT NULL" if op == "NOT_EQUALS" else f"{col} IS NULL"

        if op == "IN" and isinstance(val, (list, tuple, set)):
            if sem == ComparisonSemantics.EXACT.value:
                formatted = ", ".join(f"'{escape_sql_literal(v)}'" for v in val)
                return f"{col} IN ({formatted})"
            formatted_lower = ", ".join(f"'{escape_sql_literal(str(v).lower())}'" for v in val)
            return f"LOWER({col}) IN ({formatted_lower})"

        # EXACT: Oracle default is binary/case-sensitive
        if sem == ComparisonSemantics.EXACT.value:
            if op == "EQUALS":
                return f"{col} = '{escape_sql_literal(val)}'"
            if op == "NOT_EQUALS":
                return f"{col} != '{escape_sql_literal(val)}'"
            if op == "CONTAINS":
                return f"INSTR({col}, '{escape_sql_literal(val)}') > 0"
            if op == "STARTS_WITH":
                return f"{col} LIKE '{escape_like_pattern(str(val))}%'"
            if op == "ENDS_WITH":
                return f"{col} LIKE '%{escape_like_pattern(str(val))}'"
            return f"{col} = '{escape_sql_literal(val)}'"

        # ACCENT_INSENSITIVE (NLSSORT with BINARY_AI)
        if sem == ComparisonSemantics.ACCENT_INSENSITIVE.value:
            if op == "EQUALS":
                return f"NLSSORT({col}, 'NLS_SORT = BINARY_AI') = NLSSORT('{escape_sql_literal(val)}', 'NLS_SORT = BINARY_AI')"
            if op == "NOT_EQUALS":
                return f"NLSSORT({col}, 'NLS_SORT = BINARY_AI') != NLSSORT('{escape_sql_literal(val)}', 'NLS_SORT = BINARY_AI')"
            return f"REGEXP_LIKE({col}, '{escape_regex_pattern(str(val))}', 'i')"

        # CASE_INSENSITIVE (NLSSORT with BINARY_CI)
        effective_op = sem if sem in ("CONTAINS", "STARTS_WITH", "ENDS_WITH") else op

        if effective_op == "EQUALS":
            return f"NLSSORT({col}, 'NLS_SORT = BINARY_CI') = NLSSORT('{escape_sql_literal(val)}', 'NLS_SORT = BINARY_CI')"
        if effective_op == "NOT_EQUALS":
            return f"NLSSORT({col}, 'NLS_SORT = BINARY_CI') != NLSSORT('{escape_sql_literal(val)}', 'NLS_SORT = BINARY_CI')"
        if effective_op == "CONTAINS":
            return f"INSTR(LOWER({col}), LOWER('{escape_sql_literal(val)}')) > 0"
        if effective_op == "STARTS_WITH":
            return f"LOWER({col}) LIKE LOWER('{escape_like_pattern(str(val))}') || '%'"
        if effective_op == "ENDS_WITH":
            return f"LOWER({col}) LIKE '%' || LOWER('{escape_like_pattern(str(val))}')"

        return f"NLSSORT({col}, 'NLS_SORT = BINARY_CI') = NLSSORT('{escape_sql_literal(val)}', 'NLS_SORT = BINARY_CI')"

    # ── 6. ANSI Standard Fallback ──────────────────────────────────────
    @classmethod
    def _compile_standard(cls, c: SemanticComparison) -> str:
        col = c.column
        if c.entity_pk is not None:
            return f"{col} = {cls._format_val(c.entity_pk)}"
        sem = c.comparison_semantics.upper()
        val = c.value
        if sem == ComparisonSemantics.EXACT.value:
            return f"{col} = '{escape_sql_literal(val)}'"
        return f"LOWER({col}) = LOWER('{escape_sql_literal(val)}')"

    @classmethod
    def _format_val(cls, val: Any) -> str:
        if isinstance(val, (int, float)):
            return str(val)
        return f"'{escape_sql_literal(val)}'"

    @classmethod
    def _build_pattern(cls, op: str, val: Any) -> str:
        escaped = escape_like_pattern(str(val))
        if op == "CONTAINS":
            return f"%{escaped}%"
        if op == "STARTS_WITH":
            return f"{escaped}%"
        if op == "ENDS_WITH":
            return f"%{escaped}"
        return escaped


def infer_comparison_semantics(
    user_request: str,
    column: str = "",
    value: Any = None,
    field_metadata: Any | None = None,
) -> ComparisonSemantics:
    """Infer the appropriate comparison semantics based on user intent and schema metadata."""
    req_lower = user_request.lower()

    # 1. Explicit case-sensitivity keywords
    if re.search(r"\b(exact\s+case|case[- ]sensitive|exact\s+match|strictly|match\s+case)\b", req_lower):
        return ComparisonSemantics.EXACT

    # 2. Explicit accent-insensitivity keywords
    if re.search(r"\b(accent[- ]insensitive|ignor(e|ing)\s+accents?|without\s+accents?|unaccent|diacritics?)\b", req_lower):
        return ComparisonSemantics.ACCENT_INSENSITIVE

    # 3. Pattern / Substring matching keywords
    if re.search(r"\b(starts?\s+with|starting\s+with|begins?\s+with)\b", req_lower):
        return ComparisonSemantics.STARTS_WITH
    if re.search(r"\b(ends?\s+with|ending\s+with)\b", req_lower):
        return ComparisonSemantics.ENDS_WITH
    if re.search(r"\b(contains?|containing|includes?|including)\b", req_lower):
        return ComparisonSemantics.CONTAINS

    # 4. Check column metadata if available (e.g. collation or type)
    if field_metadata and hasattr(field_metadata, "collation") and field_metadata.collation:
        collat = str(field_metadata.collation).lower()
        if "_bin" in collat or "_cs" in collat:
            return ComparisonSemantics.EXACT
        if "_ai" in collat:
            return ComparisonSemantics.ACCENT_INSENSITIVE
        if "_ci" in collat or "nocase" in collat:
            return ComparisonSemantics.CASE_INSENSITIVE

    # 5. Default for natural language entity/string queries: CASE_INSENSITIVE
    return ComparisonSemantics.CASE_INSENSITIVE


def extract_entity_primary_key(resolved_entity: str) -> tuple[str, Any] | None:
    """Extract stable primary key identifier from a resolved entity string.

    Examples:
        "Sanoobar (emp_no: 10001)" -> ("emp_no", 10001)
        "Tokuyasu Pesch (emp_no: 10002)" -> ("emp_no", 10002)
        "Digital Marketing (id: d009)" -> ("id", "d009")
        "emp_no: 10045" -> ("emp_no", 10045)
    """
    if not resolved_entity:
        return None

    match = re.search(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*([^\s,\)]+)", resolved_entity)
    if match:
        pk_col = match.group(1).lower()
        raw_val = match.group(2).strip("'\"")
        if raw_val.isdigit():
            return pk_col, int(raw_val)
        return pk_col, raw_val

    return None


def compile_comparison(
    column: str,
    value: Any,
    operator: str = ComparisonOperator.EQUALS.value,
    semantics: str | ComparisonSemantics = ComparisonSemantics.CASE_INSENSITIVE,
    dialect: str = "postgres",
    collation: str | None = None,
    entity_pk: str | int | None = None,
) -> str:
    """Convenience helper to compile a semantic comparison into dialect SQL."""
    sem_val = semantics.value if isinstance(semantics, ComparisonSemantics) else str(semantics)
    op_val = operator.value if isinstance(operator, ComparisonOperator) else str(operator)
    comp = SemanticComparison(
        column=column,
        operator=op_val,
        value=value,
        comparison_semantics=sem_val,
        collation=collation,
        entity_pk=entity_pk,
    )
    return DialectComparisonCompiler.compile(comp, dialect=dialect)

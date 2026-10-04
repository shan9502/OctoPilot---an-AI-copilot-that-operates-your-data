"""Tests for the database-agnostic comparison semantics layer and dialect compilers."""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

from app.capabilities.comparison import (
    ComparisonOperator,
    ComparisonSemantics,
    DialectComparisonCompiler,
    SemanticComparison,
    compile_comparison,
    extract_entity_primary_key,
    infer_comparison_semantics,
)
from app.capabilities.database import DatabaseCapability
from app.connectors.sql.postgresql import PostgreSQLConnector


# =========================================================================
# 1. Dialect Compilation Across Database Engines
# =========================================================================

def test_postgresql_comparison_compilation():
    """Verify PostgreSQL-specific semantic compilation."""
    # Case-insensitive EQUALS uses ILIKE
    ci_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="postgres")
    assert ci_sql == "first_name ILIKE 'Sanoobar'"

    # EXACT EQUALS uses standard =
    exact_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="postgres")
    assert exact_sql == "first_name = 'Sanoobar'"

    # ACCENT_INSENSITIVE uses unaccent()
    accent_sql = compile_comparison("last_name", "Péché", semantics=ComparisonSemantics.ACCENT_INSENSITIVE, dialect="postgres")
    assert accent_sql == "unaccent(last_name) ILIKE unaccent('Péché')"

    # CONTAINS, STARTS_WITH, ENDS_WITH
    contains_sql = compile_comparison("title", "engineer", semantics=ComparisonSemantics.CONTAINS, dialect="postgres")
    assert contains_sql == "title ILIKE '%engineer%'"

    starts_sql = compile_comparison("title", "Senior", semantics=ComparisonSemantics.STARTS_WITH, dialect="postgres")
    assert starts_sql == "title ILIKE 'Senior%'"

    ends_sql = compile_comparison("dept_name", "Marketing", semantics=ComparisonSemantics.ENDS_WITH, dialect="postgres")
    assert ends_sql == "dept_name ILIKE '%Marketing'"

    # IN set (case-insensitive)
    in_sql = compile_comparison("first_name", ["Sanoobar", "Tokuyasu"], operator="IN", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="postgres")
    assert in_sql == "LOWER(first_name) IN ('sanoobar', 'tokuyasu')"


def test_mysql_comparison_compilation():
    """Verify MySQL-specific semantic compilation."""
    # Default MySQL is case-insensitive
    ci_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="mysql")
    assert ci_sql == "first_name = 'Sanoobar'"

    # EXACT forces binary collation
    exact_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="mysql")
    assert exact_sql == "first_name COLLATE utf8mb4_bin = 'Sanoobar'"

    # ACCENT_INSENSITIVE uses utf8mb4_0900_ai_ci
    accent_sql = compile_comparison("last_name", "Péché", semantics=ComparisonSemantics.ACCENT_INSENSITIVE, dialect="mysql")
    assert accent_sql == "last_name COLLATE utf8mb4_0900_ai_ci = 'Péché'"

    # CONTAINS
    contains_sql = compile_comparison("title", "engineer", semantics=ComparisonSemantics.CONTAINS, dialect="mysql")
    assert contains_sql == "title LIKE '%engineer%'"

    # EXACT CONTAINS forces binary collation
    exact_contains_sql = compile_comparison("title", "engineer", operator="CONTAINS", semantics=ComparisonSemantics.EXACT, dialect="mysql")
    assert exact_contains_sql == "title COLLATE utf8mb4_bin LIKE '%engineer%'"


def test_sqlite_comparison_compilation():
    """Verify SQLite-specific semantic compilation."""
    # Case-insensitive uses COLLATE NOCASE
    ci_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="sqlite")
    assert ci_sql == "first_name = 'Sanoobar' COLLATE NOCASE"

    # EXACT uses standard = (case-sensitive in SQLite)
    exact_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    assert exact_sql == "first_name = 'Sanoobar'"

    # CONTAINS uses LIKE (ASCII case-insensitive in SQLite)
    contains_sql = compile_comparison("title", "engineer", semantics=ComparisonSemantics.CONTAINS, dialect="sqlite")
    assert contains_sql == "title LIKE '%engineer%'"

    # EXACT CONTAINS uses INSTR
    exact_contains = compile_comparison("title", "engineer", operator="CONTAINS", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    assert exact_contains == "INSTR(title, 'engineer') > 0"


def test_mssql_comparison_compilation():
    """Verify SQL Server (T-SQL) semantic compilation."""
    # Case-insensitive uses Latin1_General_CI_AS
    ci_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="mssql")
    assert ci_sql == "first_name COLLATE Latin1_General_CI_AS = 'Sanoobar'"

    # EXACT uses Latin1_General_CS_AS
    exact_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="mssql")
    assert exact_sql == "first_name COLLATE Latin1_General_CS_AS = 'Sanoobar'"

    # ACCENT_INSENSITIVE uses Latin1_General_CI_AI
    accent_sql = compile_comparison("last_name", "Péché", semantics=ComparisonSemantics.ACCENT_INSENSITIVE, dialect="mssql")
    assert accent_sql == "last_name COLLATE Latin1_General_CI_AI = 'Péché'"


def test_oracle_comparison_compilation():
    """Verify Oracle semantic compilation."""
    # Case-insensitive uses NLSSORT with BINARY_CI
    ci_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="oracle")
    assert ci_sql == "NLSSORT(first_name, 'NLS_SORT = BINARY_CI') = NLSSORT('Sanoobar', 'NLS_SORT = BINARY_CI')"

    # EXACT uses standard =
    exact_sql = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="oracle")
    assert exact_sql == "first_name = 'Sanoobar'"

    # ACCENT_INSENSITIVE uses NLSSORT with BINARY_AI
    accent_sql = compile_comparison("last_name", "Péché", semantics=ComparisonSemantics.ACCENT_INSENSITIVE, dialect="oracle")
    assert accent_sql == "NLSSORT(last_name, 'NLS_SORT = BINARY_AI') = NLSSORT('Péché', 'NLS_SORT = BINARY_AI')"


# =========================================================================
# 2. Live Execution Proving Case Variations & Exact Behavior
# =========================================================================

def test_live_execution_case_variations_and_exact_sensitivity():
    """Execute compiled comparisons in database to prove:
    - 'Sanoobar', 'sanoobar', 'SANOOBAR', 'SaNoObAr' match under CASE_INSENSITIVE.
    - Only 'Sanoobar' matches under EXACT, strictly rejecting the other 3.
    """
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE employees (emp_no INT PRIMARY KEY, first_name TEXT, last_name TEXT)")
    con.executemany(
        "INSERT INTO employees VALUES (?, ?, ?)",
        [
            (10001, "Sanoobar", "H"),
            (10002, "sanoobar", "H"),
            (10003, "SANOOBAR", "H"),
            (10004, "SaNoObAr", "H"),
            (10005, "Tokuyasu", "Pesch"),
        ],
    )

    # 1. CASE_INSENSITIVE: Search for 'Sanoobar'
    ci_clause = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="sqlite")
    ci_rows = con.execute(f"SELECT emp_no, first_name FROM employees WHERE {ci_clause}").fetchall()
    matched_names = {r[1] for r in ci_rows}
    assert len(ci_rows) == 4
    assert matched_names == {"Sanoobar", "sanoobar", "SANOOBAR", "SaNoObAr"}

    # Searching with any casing ('sanoobar', 'SANOOBAR', 'SaNoObAr') finds all 4
    for query_val in ("sanoobar", "SANOOBAR", "SaNoObAr"):
        q_clause = compile_comparison("first_name", query_val, semantics=ComparisonSemantics.CASE_INSENSITIVE, dialect="sqlite")
        rows = con.execute(f"SELECT emp_no FROM employees WHERE {q_clause}").fetchall()
        assert len(rows) == 4

    # 2. EXACT: Explicit case-sensitive search for 'Sanoobar'
    exact_clause = compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    exact_rows = con.execute(f"SELECT emp_no, first_name FROM employees WHERE {exact_clause}").fetchall()
    assert len(exact_rows) == 1
    assert exact_rows[0][0] == 10001
    assert exact_rows[0][1] == "Sanoobar"

    # Searching for exact 'sanoobar' matches only emp_no 10002
    exact_lower = compile_comparison("first_name", "sanoobar", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    lower_rows = con.execute(f"SELECT emp_no FROM employees WHERE {exact_lower}").fetchall()
    assert len(lower_rows) == 1
    assert lower_rows[0][0] == 10002

    # Searching for exact 'SANOOBAR' matches only emp_no 10003
    exact_upper = compile_comparison("first_name", "SANOOBAR", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    upper_rows = con.execute(f"SELECT emp_no FROM employees WHERE {exact_upper}").fetchall()
    assert len(upper_rows) == 1
    assert upper_rows[0][0] == 10003

    # Searching for exact 'SaNoObAr' matches only emp_no 10004
    exact_mixed = compile_comparison("first_name", "SaNoObAr", semantics=ComparisonSemantics.EXACT, dialect="sqlite")
    mixed_rows = con.execute(f"SELECT emp_no FROM employees WHERE {exact_mixed}").fetchall()
    assert len(mixed_rows) == 1
    assert mixed_rows[0][0] == 10004


def test_live_execution_substring_and_pattern_comparisons():
    """Verify CONTAINS, STARTS_WITH, and ENDS_WITH execution."""
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE titles (emp_no INT, title TEXT)")
    con.executemany(
        "INSERT INTO titles VALUES (?, ?)",
        [
            (10001, "Senior AI Engineer"),
            (10002, "Junior AI engineer"),
            (10003, "Staff Software Engineer"),
            (10004, "Product Manager"),
        ],
    )

    # CONTAINS: 'ai'
    contains_ai = compile_comparison("title", "ai", semantics=ComparisonSemantics.CONTAINS, dialect="sqlite")
    rows_ai = con.execute(f"SELECT emp_no FROM titles WHERE {contains_ai}").fetchall()
    assert len(rows_ai) == 2
    assert {r[0] for r in rows_ai} == {10001, 10002}

    # STARTS_WITH: 'Senior'
    starts_senior = compile_comparison("title", "Senior", semantics=ComparisonSemantics.STARTS_WITH, dialect="sqlite")
    rows_senior = con.execute(f"SELECT emp_no FROM titles WHERE {starts_senior}").fetchall()
    assert len(rows_senior) == 1
    assert rows_senior[0][0] == 10001

    # ENDS_WITH: 'Engineer'
    ends_eng = compile_comparison("title", "Engineer", semantics=ComparisonSemantics.ENDS_WITH, dialect="sqlite")
    rows_eng = con.execute(f"SELECT emp_no FROM titles WHERE {ends_eng}").fetchall()
    assert len(rows_eng) == 3


# =========================================================================
# 3. Intent-Level Semantics Resolution
# =========================================================================

def test_infer_comparison_semantics_from_intent():
    """Verify inference of comparison semantics from natural language prompts."""
    # Natural queries default to CASE_INSENSITIVE
    assert infer_comparison_semantics("find employee sanoobar") == ComparisonSemantics.CASE_INSENSITIVE
    assert infer_comparison_semantics("who is Tokuyasu Pesch?") == ComparisonSemantics.CASE_INSENSITIVE
    assert infer_comparison_semantics("look up department marketing") == ComparisonSemantics.CASE_INSENSITIVE

    # Explicit case-sensitivity keywords
    assert infer_comparison_semantics("find exact case 'Sanoobar'") == ComparisonSemantics.EXACT
    assert infer_comparison_semantics("case-sensitive search for code 'US'") == ComparisonSemantics.EXACT
    assert infer_comparison_semantics("exact match on status 'ACTIVE'") == ComparisonSemantics.EXACT
    assert infer_comparison_semantics("match case for password hash") == ComparisonSemantics.EXACT

    # Accent-insensitivity keywords
    assert infer_comparison_semantics("search accent-insensitive for Péché") == ComparisonSemantics.ACCENT_INSENSITIVE
    assert infer_comparison_semantics("find employee René ignoring accents") == ComparisonSemantics.ACCENT_INSENSITIVE

    # Pattern keywords
    assert infer_comparison_semantics("departments starting with 'Dig'") == ComparisonSemantics.STARTS_WITH
    assert infer_comparison_semantics("titles ending with 'Engineer'") == ComparisonSemantics.ENDS_WITH
    assert infer_comparison_semantics("names containing 'an'") == ComparisonSemantics.CONTAINS


# =========================================================================
# 4. Entity Resolution & Stable Primary Key Reuse
# =========================================================================

def test_extract_entity_primary_key():
    """Verify extraction of stable primary keys from resolved entities."""
    assert extract_entity_primary_key("Sanoobar (emp_no: 10001)") == ("emp_no", 10001)
    assert extract_entity_primary_key("Tokuyasu Pesch (emp_no: 10002)") == ("emp_no", 10002)
    assert extract_entity_primary_key("Digital Marketing (id: d009)") == ("id", "d009")
    assert extract_entity_primary_key("emp_no: 10045") == ("emp_no", 10045)
    assert extract_entity_primary_key("") is None
    assert extract_entity_primary_key("Just a name without ID") is None


def test_entity_pk_bypasses_string_comparison_in_all_dialects():
    """When an entity's primary key is resolved, compile_comparison generates direct PK matching across all dialects."""
    for dialect in ("postgres", "mysql", "sqlite", "mssql", "oracle"):
        # Integer PK
        sql_int = compile_comparison("emp_no", "Sanoobar", entity_pk=10001, dialect=dialect)
        assert sql_int == "emp_no = 10001"

        # String Code PK (e.g. 'd001')
        sql_str = compile_comparison("id", "Digital Marketing", entity_pk="d001", dialect=dialect)
        assert sql_str == "id = 'd001'"


# =========================================================================
# 5. Connector and DatabaseCapability Integration
# =========================================================================

def test_connector_and_database_capability_compile_comparison():
    """Verify that DatabaseConnector and DatabaseCapability expose compile_comparison natively."""
    pg_conn = PostgreSQLConnector()
    assert pg_conn.dialect == "postgres"

    # Call on connector directly
    sql_pg = pg_conn.compile_comparison("first_name", "Sanoobar", semantics=ComparisonSemantics.CASE_INSENSITIVE)
    assert sql_pg == "first_name ILIKE 'Sanoobar'"

    # Call through DatabaseCapability
    mock_repo = MagicMock()
    db_cap = DatabaseCapability(mock_repo)

    comparison_dict = {
        "column": "first_name",
        "value": "Sanoobar",
        "operator": "EQUALS",
        "comparison_semantics": "CASE_INSENSITIVE",
    }
    compiled_via_cap = db_cap.compile_comparison(pg_conn, comparison_dict)
    assert compiled_via_cap == "first_name ILIKE 'Sanoobar'"

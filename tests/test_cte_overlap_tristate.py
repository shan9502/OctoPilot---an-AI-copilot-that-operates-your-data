"""Comprehensive tests for CTE mutation overlap tri-state detection:
- CONFIRMED_OVERLAP
- PROVABLY_DISJOINT
- UNKNOWN
"""

from __future__ import annotations

from unittest.mock import MagicMock

from app.capabilities.safety import (
    OverlapStatus,
    ReadAndValidateCapability,
    prove_predicates_disjoint,
)
from app.connectors.base import QueryResult


# =========================================================================
# 1. Unit Tests for AST Disjointness Prover
# =========================================================================

def test_ast_prover_distinct_constants():
    is_disjoint, reason = prove_predicates_disjoint("emp_no = 10001", "emp_no = 10002")
    assert is_disjoint is True
    assert "mutually exclusive constants" in reason


def test_ast_prover_disjoint_in_sets():
    is_disjoint, reason = prove_predicates_disjoint("id IN (1, 2)", "id IN (3, 4)")
    assert is_disjoint is True
    assert "disjoint IN sets" in reason


def test_ast_prover_overlapping_in_sets():
    is_disjoint, reason = prove_predicates_disjoint("id IN (1, 2, 3)", "id IN (3, 4, 5)")
    assert is_disjoint is False


def test_ast_prover_equality_vs_inequality():
    is_disjoint, reason = prove_predicates_disjoint("status = 'active'", "status != 'active'")
    assert is_disjoint is True
    assert "both equal and not equal" in reason


def test_ast_prover_disjoint_numeric_ranges():
    is_disjoint, reason = prove_predicates_disjoint("salary < 30000", "salary >= 50000")
    assert is_disjoint is True
    assert "disjoint ranges" in reason


def test_ast_prover_nullability_contradiction():
    is_disjoint, reason = prove_predicates_disjoint("dept_no IS NULL", "dept_no IS NOT NULL")
    assert is_disjoint is True
    assert "cannot be both NULL and NOT NULL" in reason


def test_ast_prover_dnf_or_decomposition():
    # (status = 'A' OR status = 'B') vs (status = 'C')
    is_disjoint, reason = prove_predicates_disjoint("(status = 'A' OR status = 'B')", "status = 'C'")
    assert is_disjoint is True
    assert "status" in reason


def test_ast_prover_table_alias_normalization():
    is_disjoint, reason = prove_predicates_disjoint("s1.emp_no = 10001", "s2.emp_no = 10002")
    assert is_disjoint is True
    assert "emp_no" in reason


def test_ast_prover_subqueries_cannot_be_proven_disjoint():
    is_disjoint, reason = prove_predicates_disjoint("emp_no IN (SELECT emp_no FROM dept_emp)", "emp_no = 10001")
    assert is_disjoint is False
    assert "subquery" in reason.lower()


def test_ast_prover_functions_cannot_be_proven_disjoint():
    is_disjoint, reason = prove_predicates_disjoint("LOWER(status) = 'active'", "status = 'inactive'")
    assert is_disjoint is False
    assert "function" in reason.lower() or "complex" in reason.lower()


def test_ast_prover_independent_columns_cannot_be_proven_disjoint():
    is_disjoint, reason = prove_predicates_disjoint("dept_no = 'd001'", "salary > 50000")
    assert is_disjoint is False
    assert "no provable contradiction" in reason.lower()


# =========================================================================
# 2. End-to-End Safety Capability Tri-State Detection
# =========================================================================

def test_safety_cte_provably_disjoint():
    """PROVABLY_DISJOINT does not trigger overlap warnings and allows proceeding."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001
    ),
    u2 AS (
        UPDATE salaries SET salary = 70000 WHERE emp_no = 10002
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no", "salary"], rows=[{"emp_no": 10001, "salary": 50000}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.PROVABLY_DISJOINT.value
    assert report.has_overlapping_mutations is False
    assert report.is_safe_to_proceed is True
    assert any("provably disjoint" in p for p in report.potential_side_effects)
    # Ensure no dynamic intersection query was executed since it was statically proven
    overlap_queries = [call[0][0] for call in connector.execute.call_args_list if "overlap_count" in call[0][0].lower()]
    assert len(overlap_queries) == 0


def test_safety_cte_confirmed_overlap_static_identical():
    """Identical WHERE criteria is immediately CONFIRMED_OVERLAP and blocked."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2025-01-01' WHERE emp_no = 10001
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.CONFIRMED_OVERLAP.value
    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert any("identical row criteria" in e for e in report.validation_errors)


def test_safety_cte_confirmed_overlap_dynamic():
    """Different WHERE clauses that match live rows in database are CONFIRMED_OVERLAP and blocked."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001 AND from_date = '2023-01-01'
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2025-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 1}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.CONFIRMED_OVERLAP.value
    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert len(report.overlapping_mutation_details) == 1
    assert report.overlapping_mutation_details[0]["overlap_count"] == 1


def test_safety_cte_unknown_overlap_requires_approval():
    """Predicates not provably disjoint and 0 rows in snapshot are marked UNKNOWN and require human approval."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=False)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE dept_no = 'd001'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE salary > 50000
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            # Current snapshot has 0 intersection
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 0}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 10}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.UNKNOWN.value
    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is True
    assert report.risk_assessment == "high"
    assert any("Overlap UNKNOWN" in p for p in report.potential_side_effects)
    assert any("cannot be statically proven disjoint" in p for p in report.potential_side_effects)


def test_safety_cte_unknown_overlap_blocked_when_configured():
    """When block_unknown_overlap=True, UNKNOWN overlap stops execution with validation error."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE dept_no = 'd001'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE salary > 50000
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 0}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 10}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.UNKNOWN.value
    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert any("Uncertain CTE mutation overlap" in e for e in report.validation_errors)


def test_safety_cte_update_from_join_is_unknown():
    """UPDATE with FROM clause cannot be proven disjoint statically; marked UNKNOWN even if snapshot count is 0."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=False)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries s SET salary = s.salary * 1.1 FROM dept_emp de WHERE s.emp_no = de.emp_no AND de.dept_no = 'd001'
    ),
    u2 AS (
        UPDATE salaries s SET salary = s.salary * 1.05 FROM dept_emp de WHERE s.emp_no = de.emp_no AND de.dept_no = 'd002'
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 0}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 5}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.overlap_status == OverlapStatus.UNKNOWN.value
    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is True
    assert report.risk_assessment == "high"
    assert any("FROM/JOIN clauses" in p or "Overlap UNKNOWN" in p for p in report.potential_side_effects)

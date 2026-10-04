"""Tests for the mandatory Read → Validate → Confirm → Execute safety workflow for UPDATE and DELETE operations."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.capabilities.safety import OverlapStatus, ReadAndValidateCapability, SafetyImpactReport
from app.connectors.base import DatabaseConnector, QueryResult
from app.llm.base import LLMResponse
from app.schema.models import (
    DatabaseSchema,
    EntitySchema,
    FieldSchema,
    FieldType,
    RelationshipSchema,
)


def _make_schema():
    return DatabaseSchema(
        database_name="employees",
        entities=[
            EntitySchema(
                name="department",
                fields=[
                    FieldSchema(name="id", native_type="char(4)", normalized_type=FieldType.STRING, primary_key=True),
                    FieldSchema(name="dept_name", native_type="varchar(40)", normalized_type=FieldType.STRING),
                ],
            ),
            EntitySchema(
                name="department_employee",
                fields=[
                    FieldSchema(name="employee_id", native_type="int", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="department_id", native_type="char(4)", normalized_type=FieldType.STRING, primary_key=True),
                ],
            ),
        ],
        relationships=[
            RelationshipSchema(
                name="dept_emp_ibfk_2",
                from_entity="department_employee",
                from_field="department_id",
                to_entity="department",
                to_field="id",
            ),
        ],
    )


class MockConnector(DatabaseConnector):
    """Mock connector returning configurable pre-read and child count results."""

    def __init__(self, target_rows: list[dict] | None = None, dep_count: int = 0) -> None:
        self.target_rows = target_rows or []
        self.dep_count = dep_count
        self.executed_queries: list[str] = []

    def connect(self, metadata: dict) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def test_connection(self) -> bool:
        return True

    def discover_schema(self) -> DatabaseSchema:
        return _make_schema()

    def execute(self, sql: str, **kwargs) -> QueryResult:
        self.executed_queries.append(sql)
        sql_upper = sql.strip().upper()

        # Handle child dependency count query
        if "FROM DEPARTMENT_EMPLOYEE" in sql_upper:
            return QueryResult(
                columns=["dep_count"],
                rows=[{"dep_count": self.dep_count}],
                row_count=1,
            )

        # Handle target table count query
        if "COUNT(*)" in sql_upper and "FROM EMPLOYEES.DEPARTMENT" in sql_upper:
            return QueryResult(
                columns=["total_count"],
                rows=[{"total_count": len(self.target_rows)}],
                row_count=1,
            )

        # Handle target table select query
        if "SELECT * FROM EMPLOYEES.DEPARTMENT" in sql_upper:
            return QueryResult(
                columns=["id", "dept_name"],
                rows=self.target_rows,
                row_count=len(self.target_rows),
            )

        # Handle delete execution
        if sql_upper.startswith("DELETE"):
            return QueryResult(
                columns=[],
                rows=[],
                rows_affected=len(self.target_rows),
            )

        # Fallback query
        return QueryResult(columns=["val"], rows=[{"val": 1}], row_count=1)

    def begin_transaction(self) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass

    @property
    def is_connected(self) -> bool:
        return True


# ── 1. Read Before Write & Impact Tool Tests ─────────────────────────────────


def test_safety_tool_reads_before_write():
    """Safety capability must pre-read matching records and count before permitting delete."""
    connector = MockConnector(target_rows=[{"id": "d009", "dept_name": "Digital Marketing"}])
    schema = _make_schema()
    safety = ReadAndValidateCapability(dialect="postgres")

    sql = "DELETE FROM employees.department WHERE dept_name = 'Digital Marketing'"
    report = safety.analyze_and_read(connector, "conn-1", sql, schema=schema)

    assert report.operation == "DELETE"
    assert report.affected_count == 1
    assert len(report.affected_records) == 1
    assert report.affected_records[0]["id"] == "d009"
    assert report.is_safe_to_proceed is True
    assert report.risk_assessment in {"high", "moderate"}
    # Verify pre-read queries were run
    assert any("count(*)" in q.lower() for q in connector.executed_queries)
    assert any("select * from" in q.lower() for q in connector.executed_queries)


def test_safety_tool_blocks_when_no_records_found():
    """When target records do not exist, pre-read must identify 0 records and block execution."""
    connector = MockConnector(target_rows=[])
    schema = _make_schema()
    safety = ReadAndValidateCapability(dialect="postgres")

    sql = "DELETE FROM employees.department WHERE dept_name = 'Nonexistent Dept'"
    report = safety.analyze_and_read(connector, "conn-1", sql, schema=schema)

    assert report.affected_count == 0
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert any("No matching records found" in err for err in report.validation_errors)


def test_safety_tool_blocks_when_foreign_key_dependencies_exist():
    """When child rows exist in dependent tables, the tool must detect them and block the delete."""
    connector = MockConnector(
        target_rows=[{"id": "d005", "dept_name": "Development"}],
        dep_count=42,  # 42 employees assigned
    )
    schema = _make_schema()
    safety = ReadAndValidateCapability(dialect="postgres")

    sql = "DELETE FROM employees.department WHERE dept_name = 'Development'"
    report = safety.analyze_and_read(connector, "conn-1", sql, schema=schema)

    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert report.dependent_records.get("department_employee") == 42
    assert any("dependent record(s)" in err for err in report.validation_errors)
    assert any("foreign key constraint" in err.lower() for err in report.validation_errors)


# ── 2. LangGraph Safety Workflow Routing Tests ───────────────────────────────


def test_workflow_halts_on_validation_blocker_without_approval():
    """If pre-write validation fails, the agent must route to handle_validation_findings and halt."""
    connector = MockConnector(target_rows=[])  # 0 records found
    schema = _make_schema()

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "TABLE: employees.department"

    db_cap = MagicMock()
    validator = MagicMock()
    validator.validate.return_value = MagicMock(valid=True, errors=[], warnings=[], normalized_sql=None)

    llm = MagicMock()
    llm.generate.return_value = LLMResponse(
        content="I checked the database and found no matching records for that department. No changes were made."
    )
    llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={
            "sql": "DELETE FROM employees.department WHERE dept_name = 'Ghost Dept'",
            "explanation": "Delete nonexistent department",
        },
    )

    safety = ReadAndValidateCapability(dialect="postgres")
    nodes = AgentNodes(
        llm=llm,
        schema_capability=schema_cap,
        database_capability=db_cap,
        safety_capability=safety,
        connector=connector,
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    result = graph.invoke({
        "connection_id": "conn-1",
        "user_request": "remove the department called Ghost Dept",
        "goal": "remove the department called Ghost Dept",
        "intent": "delete",
        "complexity": "simple",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
    })

    # Must NOT have created an approval and must NOT have executed!
    assert result.get("approval") is None
    assert result.get("has_validation_blockers") is True
    assert "no matching records" in result.get("final_response", "").lower()
    # execute_sql was NEVER called
    db_cap.execute_query.assert_not_called()


def test_workflow_prompts_single_confirmation_when_safe():
    """When pre-read and dependency validation pass, the agent must prompt once for confirmation."""
    connector = MockConnector(
        target_rows=[{"id": "d009", "dept_name": "Digital Marketing"}],
        dep_count=0,  # 0 dependent rows
    )
    schema = _make_schema()

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "TABLE: employees.department"

    db_cap = MagicMock()
    validator = MagicMock()
    validator.validate.return_value = MagicMock(valid=True, errors=[], warnings=[], normalized_sql=None)

    llm = MagicMock()
    llm.generate.return_value = LLMResponse(
        content="I'm ready to remove the Digital Marketing department for you (1 record affected). Please reply with 'yes' to proceed or 'cancel' to keep it."
    )
    llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={
            "sql": "DELETE FROM employees.department WHERE dept_name = 'Digital Marketing'",
            "explanation": "Delete Digital Marketing",
        },
    )

    safety = ReadAndValidateCapability(dialect="postgres")
    nodes = AgentNodes(
        llm=llm,
        schema_capability=schema_cap,
        database_capability=db_cap,
        safety_capability=safety,
        connector=connector,
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    result = graph.invoke({
        "connection_id": "conn-1",
        "user_request": "remove the department called Digital Marketing",
        "goal": "remove the department called Digital Marketing",
        "intent": "delete",
        "complexity": "simple",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
    })

    # Must ask for approval with pre-read details
    assert result.get("approval") is not None
    assert result["approval"]["required"] is True
    assert result["approval"]["affected_count"] == 1
    assert "Digital Marketing" in result.get("final_response", "")
    assert "yes" in result.get("final_response", "").lower()
    db_cap.execute_query.assert_not_called()


# ── 3. Post-Execution Verification Tests ─────────────────────────────────────


def test_post_execution_verification_success():
    """Post-execution verification confirms rows affected match expected."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MockConnector(target_rows=[{"id": "d009"}])
    # For post-delete count check, return 0 remaining
    connector.execute = MagicMock(return_value=QueryResult(columns=["remaining"], rows=[{"remaining": 0}], row_count=1))

    pre_report = SafetyImpactReport(
        operation="DELETE",
        target_table="employees.department",
        where_clause="WHERE dept_name = 'Digital Marketing'",
        affected_count=1,
    )
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, "DELETE ...", pre_report, execution_result)

    assert verification["verified"] is True
    assert verification["actual_affected"] == 1
    assert "verified" in verification["diagnosis"].lower()


def test_post_execution_verification_discrepancy():
    """Post-execution verification detects discrepancy when affected count differs."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MockConnector()

    pre_report = SafetyImpactReport(
        operation="DELETE",
        target_table="employees.department",
        where_clause="WHERE dept_name = 'Digital Marketing'",
        affected_count=1,
    )
    execution_result = {"status": "success", "rows_affected": 5}  # unexpected 5 rows affected!

    verification = safety.verify_execution(connector, "DELETE ...", pre_report, execution_result)

    assert verification["verified"] is False
    assert verification["status"] == "mismatch"
    assert "Discrepancy" in verification["diagnosis"]


def test_post_execution_state_verification_single_update_success():
    """UPDATE verification must check live database state for updated values."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    # Live count check returns 1 record matching updated fields
    connector.execute.return_value = QueryResult(
        columns=["verified_count"],
        rows=[{"verified_count": 1}],
        row_count=1,
    )

    sql = "UPDATE employees.department SET dept_name = 'Cloud Engineering' WHERE id = 'd005'"
    pre_report = SafetyImpactReport(
        operation="UPDATE",
        target_table="employees.department",
        where_clause="WHERE id = 'd005'",
        affected_count=1,
    )
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, pre_report, execution_result)

    assert verification["verified"] is True
    assert verification["status"] == "success"
    assert verification["actual_affected"] == 1
    assert "employees.department" in verification["verified_tables"]
    assert verification["verified_tables"]["employees.department"]["verified"] is True

    # Assert targeted SELECT query contains updated value check
    verify_query = verification["verified_tables"]["employees.department"]["query"]
    assert "SELECT count(*)" in verify_query
    assert "dept_name = 'Cloud Engineering'" in verify_query
    assert "id = 'd005'" in verify_query


def test_post_execution_state_verification_update_failure_detected():
    """If database state does not reflect the update, verification must fail."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    # Targeted SELECT returns 0 records matching updated value
    connector.execute.return_value = QueryResult(
        columns=["verified_count"],
        rows=[{"verified_count": 0}],
        row_count=1,
    )

    sql = "UPDATE employees.department SET dept_name = 'Cloud Engineering' WHERE id = 'd005'"
    pre_report = SafetyImpactReport(
        operation="UPDATE",
        target_table="employees.department",
        where_clause="WHERE id = 'd005'",
        affected_count=1,
    )
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, pre_report, execution_result)

    assert verification["verified"] is False
    assert verification["status"] == "unverified"
    assert "State verification failed for UPDATE on 'employees.department'" in verification["diagnosis"]


def test_post_execution_state_verification_multi_table_cte_insert_success():
    """Multi-table CTE INSERT must verify each modified table and aggregate affected counts."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()

    # Both tables confirm inserted rows exist
    def fake_execute(query, **kwargs):
        return QueryResult(columns=["verified_count"], rows=[{"verified_count": 1}], row_count=1)

    connector.execute.side_effect = fake_execute

    sql = """
    WITH ins_title AS (
        INSERT INTO titles (emp_no, title, from_date, to_date)
        VALUES (10001, 'AI Engineer', '2023-01-01', '9999-01-01')
    )
    INSERT INTO salaries (emp_no, salary, from_date, to_date)
    VALUES (10001, 95000, '2023-01-01', '9999-01-01')
    """
    # PostgreSQL driver reported rows_affected = 1 (outer statement only)
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, None, execution_result)

    assert verification["verified"] is True
    assert verification["status"] == "success"
    # State-based verification aggregated counts across both tables: 1 + 1 = 2
    assert verification["actual_affected"] == 2
    assert "titles" in verification["verified_tables"]
    assert "salaries" in verification["verified_tables"]
    assert verification["verified_tables"]["titles"]["verified"] is True
    assert verification["verified_tables"]["salaries"]["verified"] is True
    assert "2 table(s)" in verification["diagnosis"]


def test_post_execution_state_verification_multi_table_cte_update_success():
    """Multi-table CTE UPDATE must verify updated state across all modified tables."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()

    connector.execute.return_value = QueryResult(
        columns=["verified_count"],
        rows=[{"verified_count": 1}],
        row_count=1,
    )

    sql = """
    WITH upd_title AS (
        UPDATE titles SET to_date = '2023-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    UPDATE salaries SET salary = 95000, to_date = '9999-01-01' WHERE emp_no = 10001 AND from_date = '2023-01-01'
    """
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, None, execution_result)

    assert verification["verified"] is True
    assert verification["status"] == "success"
    assert verification["actual_affected"] == 2
    assert "titles" in verification["verified_tables"]
    assert "salaries" in verification["verified_tables"]

    # In titles, old to_date condition was replaced by SET to_date
    title_query = verification["verified_tables"]["titles"]["query"]
    assert "emp_no = 10001" in title_query
    assert "to_date = '2023-01-01'" in title_query


def test_post_execution_state_verification_multi_table_cte_partial_failure():
    """When one table in a multi-table CTE fails state verification, overall verification must fail."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()

    def fake_execute(query, **kwargs):
        # salaries succeeds, titles fails
        if "from salaries" in query.lower():
            return QueryResult(columns=["verified_count"], rows=[{"verified_count": 1}], row_count=1)
        return QueryResult(columns=["verified_count"], rows=[{"verified_count": 0}], row_count=1)

    connector.execute.side_effect = fake_execute

    sql = """
    WITH ins_title AS (
        INSERT INTO titles (emp_no, title, from_date, to_date)
        VALUES (10001, 'AI Engineer', '2023-01-01', '9999-01-01')
    )
    INSERT INTO salaries (emp_no, salary, from_date, to_date)
    VALUES (10001, 95000, '2023-01-01', '9999-01-01')
    """
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, None, execution_result)

    assert verification["verified"] is False
    assert verification["status"] == "unverified"
    assert "titles" in verification["diagnosis"]
    assert verification["verified_tables"]["salaries"]["verified"] is True
    assert verification["verified_tables"]["titles"]["verified"] is False


def test_post_execution_state_verification_same_table_in_multiple_branches():
    """When the same table appears in multiple CTE branches (e.g. UPDATE + INSERT on salaries), both branches must be verified without collision."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    connector.execute.return_value = QueryResult(
        columns=["verified_count"],
        rows=[{"verified_count": 1}],
        row_count=1,
    )

    sql = """
    WITH upd_old AS (
        UPDATE salaries
        SET to_date = '2023-01-01'
        WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    INSERT INTO salaries (emp_no, salary, from_date, to_date)
    VALUES (10001, 95000, '2023-01-01', '9999-01-01');
    """
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, None, execution_result)

    assert verification["verified"] is True
    assert verification["status"] == "success"
    # Both branches confirmed: 1 row updated + 1 row inserted = 2
    assert verification["actual_affected"] == 2
    # Aggregated table entry
    assert "salaries" in verification["verified_tables"]
    assert verification["verified_tables"]["salaries"]["count"] == 2
    # Preserved second branch under unique key
    assert "salaries (insert #2)" in verification["verified_tables"]
    assert verification["verified_tables"]["salaries (insert #2)"]["count"] == 1
    # Both queries were executed with distinct verification targets
    assert connector.execute.call_count == 2


def test_post_execution_state_verification_update_with_from_join_clause():
    """UPDATE with PostgreSQL FROM / JOIN clause must preserve joined tables in the verification SELECT query."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    connector.execute.return_value = QueryResult(
        columns=["verified_count"],
        rows=[{"verified_count": 1}],
        row_count=1,
    )

    sql = """
    UPDATE employees AS e
    SET department_id = d.id
    FROM departments AS d
    WHERE e.dept_name = d.name AND e.emp_no = 10001;
    """
    execution_result = {"status": "success", "rows_affected": 1}

    verification = safety.verify_execution(connector, sql, None, execution_result)

    assert verification["verified"] is True
    assert verification["status"] == "success"
    assert "employees AS e" in verification["verified_tables"]

    # Assert that the FROM clause was included in the verification query
    query = verification["verified_tables"]["employees AS e"]["query"]
    assert "departments AS d" in query
    assert "e.dept_name = d.name" in query
    assert "e.emp_no = 10001" in query
    assert "department_id = d.id" in query


def test_post_execution_state_verification_insert_select_safeguard_against_table_scan():
    """INSERT ... SELECT with joined tables must NOT execute an unconstrained table scan when no literal conditions exist."""
    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    # Mock database table has 500 pre-existing rows
    connector.execute.return_value = QueryResult(
        columns=["count"],
        rows=[{"count": 500}],
        row_count=1,
    )

    sql = """
    INSERT INTO bonuses (emp_no, amount)
    SELECT e.emp_no, s.salary * 0.1
    FROM employees e
    JOIN salaries s ON e.emp_no = s.emp_no
    WHERE s.to_date = '9999-01-01';
    """

    # Scenario A: 0 rows affected by execution
    res_zero = {"status": "success", "rows_affected": 0}
    verif_zero = safety.verify_execution(connector, sql, None, res_zero)
    # Must NOT report 500 rows verified from a table scan!
    assert verif_zero["verified"] is False
    assert verif_zero["status"] == "unverified"
    assert verif_zero["actual_affected"] == 0
    # Must NOT have run an unconstrained SELECT count(*) FROM bonuses
    for call in connector.execute.call_args_list:
        assert call[0][0] != "SELECT count(*) AS verified_count FROM bonuses"

    # Scenario B: 3 rows affected by execution
    res_three = {"status": "success", "rows_affected": 3}
    verif_three = safety.verify_execution(connector, sql, None, res_three)
    assert verif_three["verified"] is True
    assert verif_three["actual_affected"] == 3


def test_dynamic_cte_overlap_detected_and_rejected():
    """Dynamic pre-execution inspection must detect when CTE branches intersect on the same row and block execution."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 75000 WHERE emp_no = 10001 AND from_date = '2023-01-01'
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2024-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            # Simulated overlap: 1 row satisfies both predicates
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 1}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no", "salary"], rows=[{"emp_no": 10001, "salary": 70000}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert len(report.overlapping_mutation_details) == 1
    assert report.overlapping_mutation_details[0]["overlap_count"] == 1
    assert report.overlapping_mutation_details[0]["table"] == "salaries"
    assert any("Conflicting CTE mutation targets detected on table 'salaries'" in e for e in report.validation_errors)
    assert any("modifying the same row more than once" in e for e in report.validation_errors)

    # Verify that the overlap intersection query was executed
    overlap_queries = [call[0][0] for call in connector.execute.call_args_list if "overlap_count" in call[0][0].lower()]
    assert len(overlap_queries) == 1
    assert "from_date = '2023-01-01'" in overlap_queries[0]
    assert "to_date = '9999-01-01'" in overlap_queries[0]


def test_dynamic_cte_provably_disjoint_mutations():
    """When concurrent CTE branches modify provably disjoint rows (emp_no 10001 vs 10002), safety classifies it as PROVABLY_DISJOINT."""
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

    assert report.has_overlapping_mutations is False
    assert report.is_safe_to_proceed is True
    assert report.overlap_status == OverlapStatus.PROVABLY_DISJOINT.value
    assert any("provably disjoint" in p for p in report.potential_side_effects)


def test_dynamic_cte_unknown_overlap_requires_approval():
    """When predicates are not provably disjoint and 0 rows match in snapshot, overlap_status is UNKNOWN and requires approval."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=False)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE hire_date > '2020-01-01'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE gender = 'F'
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            # 0 overlapping rows in current snapshot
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
    assert any("Overlap UNKNOWN" in p for p in report.potential_side_effects)


def test_dynamic_cte_unknown_overlap_blocked_when_configured():
    """When block_unknown_overlap=True, UNKNOWN overlap halts execution."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE hire_date > '2020-01-01'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE gender = 'F'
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
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert any("Uncertain CTE mutation overlap" in e for e in report.validation_errors)


def test_dynamic_cte_overlapping_update_delete_blocked():
    """Concurrent UPDATE and DELETE on overlapping rows must be blocked before execution."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET to_date = '2023-01-01' WHERE emp_no = 10001
    ),
    d1 AS (
        DELETE FROM salaries WHERE salary < 60000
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

    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is False
    assert report.risk_assessment == "blocked"
    assert any("UPDATE and DELETE" in e for e in report.validation_errors)


def test_dynamic_cte_overlap_requires_approval_when_rejection_disabled():
    """When reject_overlapping_mutations is False, detected overlap marks risk as high and adds approval warnings without blocking."""
    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=False)
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 75000 WHERE emp_no = 10001 AND from_date = '2023-01-01'
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2024-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    SELECT * FROM u1;
    """

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 2}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 2}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    report = safety.analyze_and_read(connector, "conn1", sql)

    assert report.has_overlapping_mutations is True
    assert report.is_safe_to_proceed is True
    assert report.risk_assessment == "high"
    assert len(report.validation_errors) == 0
    assert any("WARNING: Conflicting CTE mutation targets detected" in p for p in report.potential_side_effects)


def test_graph_blocks_and_explains_overlapping_cte_mutations():
    """In the LangGraph workflow, an overlapping CTE mutation halts at handle_validation_findings without executing."""
    connector = MagicMock()

    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 80000 WHERE emp_no = 10001 AND from_date = '2023-01-01'
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2024-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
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

    llm = MagicMock()
    llm.generate.return_value = LLMResponse(
        content="I noticed that multiple parts of this request attempt to update the same salary record at the same time. In PostgreSQL, this causes a conflict, so no changes were made. How would you like to proceed?",
    )
    llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={
            "sql": sql,
            "explanation": "Update salary and close old record",
            "intent": "update",
        },
    )

    from app.capabilities.database import DatabaseCapability
    from app.capabilities.schema import SchemaCapability
    from app.execution.validator import SQLValidator

    validator = SQLValidator(dialect="postgres")
    safety_cap = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    schema_cap = MagicMock(spec=SchemaCapability)
    schema_cap.get_schema_context.return_value = "schema context"
    schema_cap.get_schema.return_value = None
    db_cap = MagicMock(spec=DatabaseCapability)

    nodes = AgentNodes(
        llm=llm,
        schema_capability=schema_cap,
        database_capability=db_cap,
        connector=connector,
        validator=validator,
        safety_capability=safety_cap,
    )

    graph = compile_agent_graph(nodes)

    initial_state = {
        "user_request": "Update employee 10001 salary and close old record",
        "connection_id": "test_conn",
        "intent": "update",
        "generated_sql": sql,
    }

    result = graph.invoke(initial_state)

    # Must NOT have called execute_query on db_cap
    db_cap.execute_query.assert_not_called()
    assert result["has_validation_blockers"] is True
    assert "safety_report" in result
    assert result["safety_report"]["has_overlapping_mutations"] is True
    assert "no changes were made" in result["final_response"].lower()


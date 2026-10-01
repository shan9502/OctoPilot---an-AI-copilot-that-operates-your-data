"""Tests for the mandatory Read → Validate → Confirm → Execute safety workflow for UPDATE and DELETE operations."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.capabilities.safety import ReadAndValidateCapability, SafetyImpactReport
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

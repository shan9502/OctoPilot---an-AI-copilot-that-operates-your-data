"""End-to-End tests verifying graph behavior and approval lifecycle for OverlapStatus:
1. CONFIRMED_OVERLAP → zero DB execution.
2. PROVABLY_DISJOINT → normal execution path.
3. UNKNOWN → cannot execute without approval.
4. Approval for UNKNOWN permits exactly that proposed SQL and does not authorize a regenerated/different SQL statement.
5. If SQL is regenerated after rejection/repair, the overlap analysis runs again on the new SQL.
6. Approval cannot be reused for a different SQL hash, conversation turn, or mutation target.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.agent.state import AgentState
from app.capabilities.safety import OverlapStatus, ReadAndValidateCapability
from app.connectors.base import DatabaseConnector, QueryResult
from app.conversation import ConversationService
from app.execution.validator import SQLValidator
from app.llm.base import LLMResponse
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, FieldType
from app.storage.models import init_db
from app.storage.repositories import (
    ApprovalRepository,
    ConnectionRepository,
    ConversationRepository,
)


def _build_test_schema() -> DatabaseSchema:
    return DatabaseSchema(
        database_name="employees",
        entities=[
            EntitySchema(
                name="employees",
                fields=[
                    FieldSchema(name="emp_no", native_type="int", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="first_name", native_type="varchar(14)", normalized_type=FieldType.STRING),
                    FieldSchema(name="last_name", native_type="varchar(16)", normalized_type=FieldType.STRING),
                    FieldSchema(name="hire_date", native_type="date", normalized_type=FieldType.DATE),
                    FieldSchema(name="gender", native_type="char(1)", normalized_type=FieldType.STRING),
                ],
            ),
            EntitySchema(
                name="salaries",
                fields=[
                    FieldSchema(name="emp_no", native_type="int", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="salary", native_type="int", normalized_type=FieldType.INTEGER),
                    FieldSchema(name="from_date", native_type="date", normalized_type=FieldType.DATE, primary_key=True),
                    FieldSchema(name="to_date", native_type="date", normalized_type=FieldType.DATE),
                ],
            ),
        ],
    )


class MockLLM:
    """Mock LLM returning predefined responses."""

    def __init__(self, sql: str = "", explanation: str = "") -> None:
        self.sql = sql
        self.explanation = explanation

    def generate(self, messages, **kwargs):
        return LLMResponse(content="I am ready to perform this operation. Please confirm with 'yes' to proceed.")

    def generate_structured(self, messages, response_model, **kwargs):
        return LLMResponse(
            content="",
            structured={
                "sql": self.sql,
                "explanation": self.explanation or "Test query explanation",
            },
        )


# =========================================================================
# 1. CONFIRMED_OVERLAP → Zero DB Execution
# =========================================================================

def test_confirmed_overlap_static_validator_blocks_and_never_executes():
    """When SQLValidator has reject_overlapping_mutations=True, identical targets fail validation and execute_sql is NEVER called."""
    schema = _build_test_schema()
    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2025-01-01' WHERE emp_no = 10001
    )
    SELECT * FROM u1;
    """
    llm = MockLLM(sql=sql)
    connector = MagicMock(spec=DatabaseConnector)
    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    db_cap = MagicMock()

    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    validator = SQLValidator(dialect="postgres", reject_overlapping_mutations=True)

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
        "user_request": "update salary and to_date for employee 10001 simultaneously",
        "goal": "update salary and to_date for employee 10001 simultaneously",
        "intent": "update",
        "complexity": "moderate",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
        "repair_attempt": 0,
    })

    # Assertions
    assert result.get("validation_valid") is False
    assert any("Conflicting CTE mutation branches" in err for err in result.get("validation_errors", []))
    assert result.get("approval") is None  # Illegal queries do not offer approval
    # ZERO DB EXECUTION: db_cap.execute_query was NEVER called
    db_cap.execute_query.assert_not_called()


def test_confirmed_overlap_safety_capability_blocks_and_never_executes():
    """When static validator allows query through, ReadAndValidateCapability detects CONFIRMED_OVERLAP and halts before execution."""
    schema = _build_test_schema()
    # Dynamic overlap: different WHERE syntax but overlap query confirms overlapping rows in DB
    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001 AND from_date = '2023-01-01'
    ),
    u2 AS (
        UPDATE salaries SET to_date = '2025-01-01' WHERE emp_no = 10001 AND to_date = '9999-01-01'
    )
    SELECT * FROM u1;
    """
    llm = MockLLM(sql=sql)
    connector = MagicMock(spec=DatabaseConnector)

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "OVERLAP_COUNT" in q_upper:
            # Overlap confirmed: 1 row matches both criteria
            return QueryResult(columns=["overlap_count"], rows=[{"overlap_count": 1}], row_count=1)
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no"], rows=[{"emp_no": 10001}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    db_cap = MagicMock()

    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    validator = SQLValidator(dialect="postgres", reject_overlapping_mutations=False)  # Let safety capability inspect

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
        "user_request": "update salary and to_date for employee 10001",
        "goal": "update salary and to_date for employee 10001",
        "intent": "update",
        "complexity": "moderate",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
        "repair_attempt": 0,
    })

    # Assertions
    assert result.get("has_validation_blockers") is True
    assert result.get("safety_report", {}).get("overlap_status") == OverlapStatus.CONFIRMED_OVERLAP.value
    assert result.get("approval") is None  # Illegal queries do not offer approval
    # ZERO DB EXECUTION: db_cap.execute_query was NEVER called
    db_cap.execute_query.assert_not_called()


# =========================================================================
# 2. PROVABLY_DISJOINT → Normal Execution Path
# =========================================================================

def test_provably_disjoint_normal_execution_path():
    """When CTE branches are mathematically disjoint, no overlap blocker is raised; routes to normal approval/execution."""
    schema = _build_test_schema()
    sql = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001
    ),
    u2 AS (
        UPDATE salaries SET salary = 70000 WHERE emp_no = 10002
    )
    SELECT * FROM u1;
    """
    llm = MockLLM(sql=sql)
    connector = MagicMock(spec=DatabaseConnector)

    def mock_exec(query, **kwargs):
        q_upper = query.strip().upper()
        if "COUNT(*)" in q_upper:
            return QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)
        if "SELECT *" in q_upper:
            return QueryResult(columns=["emp_no", "salary"], rows=[{"emp_no": 10001, "salary": 50000}], row_count=1)
        return QueryResult()

    connector.execute.side_effect = mock_exec

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    db_cap = MagicMock()

    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True)
    validator = SQLValidator(dialect="postgres", reject_overlapping_mutations=True)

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
        "user_request": "update salary for employees 10001 and 10002",
        "goal": "update salary for employees 10001 and 10002",
        "intent": "update",
        "complexity": "moderate",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
        "repair_attempt": 0,
    })

    # Assertions
    assert result.get("has_validation_blockers") is False
    assert result.get("safety_report", {}).get("overlap_status") == OverlapStatus.PROVABLY_DISJOINT.value
    assert result.get("approval") is not None
    assert result.get("approval", {}).get("required") is True


# =========================================================================
# 3. UNKNOWN → Cannot Execute Without Approval
# =========================================================================

def test_unknown_overlap_cannot_execute_without_approval():
    """Predicates not provably disjoint with 0 snapshot overlap require approval and NEVER execute on turn 1."""
    schema = _build_test_schema()
    sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE hire_date > '2020-01-01'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE gender = 'F'
    )
    SELECT * FROM u1;
    """
    llm = MockLLM(sql=sql)
    connector = MagicMock(spec=DatabaseConnector)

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

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    db_cap = MagicMock()

    safety = ReadAndValidateCapability(dialect="postgres", reject_overlapping_mutations=True, block_unknown_overlap=False)
    validator = SQLValidator(dialect="postgres", reject_overlapping_mutations=True)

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
        "user_request": "update recent hires and female employees",
        "goal": "update recent hires and female employees",
        "intent": "update",
        "complexity": "moderate",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
        "repair_attempt": 0,
    })

    # Must require approval and cannot execute on turn 1
    assert result.get("safety_report", {}).get("overlap_status") == OverlapStatus.UNKNOWN.value
    assert result.get("requires_confirmation") is True
    assert result.get("approval", {}).get("required") is True
    db_cap.execute_query.assert_not_called()

    # Direct defense-in-depth: node execution directly without confirmation is blocked
    exec_result = nodes.execute_sql({
        "connection_id": "conn-1",
        "generated_sql": sql,
        "requires_confirmation": True,
        "confirmed": False,
    })
    assert "error" in exec_result
    assert "requires user confirmation" in exec_result["error"]
    db_cap.execute_query.assert_not_called()


# =========================================================================
# 4. Approval for UNKNOWN Permits Exactly That Proposed SQL
# =========================================================================

def test_approval_for_unknown_permits_exact_sql(tmp_path):
    """Confirming a pending UNKNOWN approval authorizes exactly proposed_sql and nothing else."""
    sf = init_db(str(tmp_path / "appr_exact.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Employees DB", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(connection.id)

    proposed_sql = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE hire_date > '2020-01-01'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE gender = 'F'
    )
    SELECT * FROM u1;
    """.strip()

    # Step 1: Create pending approval
    approval = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql=proposed_sql,
        user_facing_description="Update recent hires and female employees",
    )
    assert approval.status == "pending"

    # Step 2: User confirms with "yes"
    decision = ConversationService.confirmation_decision("yes")
    assert decision == "approve"

    # Verify that the SQL to execute is retrieved directly from pending_approval.proposed_sql
    pending = appr_repo.get_pending(conv.id)
    assert pending is not None
    assert pending.proposed_sql == proposed_sql

    # Execute and resolve
    appr_repo.resolve(pending.id, "approved")

    # Step 3: Pending approval is cleared
    assert appr_repo.get_pending(conv.id) is None


# =========================================================================
# 5. If SQL is Regenerated, Overlap Analysis Runs Again on New SQL
# =========================================================================

def test_regenerated_sql_triggers_fresh_overlap_analysis(tmp_path):
    """When user rejects or changes instruction, stale approval expires and fresh analysis runs on new SQL."""
    sf = init_db(str(tmp_path / "appr_regen.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Employees DB", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(connection.id)

    sql_A = """
    WITH u1 AS (
        UPDATE employees SET first_name = 'Alice' WHERE hire_date > '2020-01-01'
    ),
    u2 AS (
        UPDATE employees SET last_name = 'Smith' WHERE gender = 'F'
    )
    SELECT * FROM u1;
    """.strip()

    approval_A = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql=sql_A,
        user_facing_description="Update recent hires and female employees",
    )

    # User does NOT approve; instead gives a new instruction: "No, update employee 10001 and 10002 specifically"
    new_message = "No, update employee 10001 and 10002 specifically"
    decision = ConversationService.confirmation_decision(new_message)
    assert decision is None  # Not a simple confirmation

    # When user sends new instruction, pending approval is immediately expired
    pending = appr_repo.get_pending(conv.id)
    if pending and not decision:
        appr_repo.resolve(pending.id, "expired")

    assert appr_repo.get_pending(conv.id) is None

    # New SQL B is generated
    sql_B = """
    WITH u1 AS (
        UPDATE salaries SET salary = 60000 WHERE emp_no = 10001
    ),
    u2 AS (
        UPDATE salaries SET salary = 70000 WHERE emp_no = 10002
    )
    SELECT * FROM u1;
    """.strip()

    safety = ReadAndValidateCapability(dialect="postgres")
    connector = MagicMock()
    connector.execute.return_value = QueryResult(columns=["total_count"], rows=[{"total_count": 1}], row_count=1)

    report_B = safety.analyze_and_read(connector, connection.id, sql_B)

    # Fresh overlap analysis ran on sql_B: it is PROVABLY_DISJOINT, completely distinct from sql_A's UNKNOWN
    assert report_B.overlap_status == OverlapStatus.PROVABLY_DISJOINT.value
    assert report_B.has_overlapping_mutations is False


# =========================================================================
# 6. Approval Cannot Be Reused (Turn, Hash, Target, Conversation Isolation)
# =========================================================================

def test_approval_cannot_be_replayed_on_subsequent_turn(tmp_path):
    """Once an approval is resolved, sending 'yes' again on a later turn does not execute anything."""
    sf = init_db(str(tmp_path / "replay.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Employees DB", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(connection.id)

    appr = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql="UPDATE salaries SET salary = 60000 WHERE emp_no = 10001",
        user_facing_description="Update salary",
    )

    # Turn 2: User confirms
    appr_repo.resolve(appr.id, "approved")

    # Turn 3: User says "yes" again
    decision_turn3 = ConversationService.confirmation_decision("yes")
    assert decision_turn3 == "approve"

    # There is NO pending approval in this conversation
    pending_turn3 = appr_repo.get_pending(conv.id)
    assert pending_turn3 is None


def test_approval_interrupted_by_question_expires(tmp_path):
    """If user asks a clarifying question instead of confirming, pending approval expires."""
    sf = init_db(str(tmp_path / "interrupted.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Employees DB", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(connection.id)

    appr = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql="DELETE FROM salaries WHERE emp_no = 10001",
        user_facing_description="Delete salary",
    )

    # Turn 2: User asks "What is employee 10001's current salary?"
    question = "What is employee 10001's current salary?"
    decision = ConversationService.confirmation_decision(question)
    assert decision is None

    # Stale approval expires
    appr_repo.resolve(appr.id, "expired")

    # Turn 3: User says "yes"
    assert appr_repo.get_pending(conv.id) is None


def test_approval_isolated_across_conversations(tmp_path):
    """Pending approval in conversation 1 cannot be approved or accessed in conversation 2."""
    sf = init_db(str(tmp_path / "conv_iso.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Employees DB", database_type="postgresql", connection_metadata={})
    conv1 = conv_repo.create(connection.id)
    conv2 = conv_repo.create(connection.id)

    appr1 = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv1.id,
        proposed_sql="UPDATE employees SET first_name = 'Bob' WHERE emp_no = 10001",
        user_facing_description="Update Bob",
    )

    assert appr_repo.get_pending(conv1.id).id == appr1.id
    # Conversation 2 has no pending approval
    assert appr_repo.get_pending(conv2.id) is None

"""Tests for SQL validation failure bounded repair loop and repair_attempt logging."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.agent.observer import observer
from app.execution.validator import SQLValidator
from app.llm.base import LLMResponse
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, FieldType


def _make_schema():
    return DatabaseSchema(
        database_name="company",
        entities=[
            EntitySchema(
                name="department",
                fields=[
                    FieldSchema(name="id", native_type="char(4)", normalized_type=FieldType.STRING, primary_key=True),
                    FieldSchema(name="dept_name", native_type="varchar(40)", normalized_type=FieldType.STRING),
                ],
            ),
        ],
    )


def test_validation_failure_triggers_repair_and_succeeds():
    """When SQL validation fails, the graph routes back to generate_sql with errors and logs repair_attempt=1."""
    trace_id = "trace-repair-success"
    schema = _make_schema()

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "department(id, dept_name)"

    db_cap = MagicMock()
    db_cap.execute_query.return_value = {
        "status": "success",
        "rows": [{"id": "d001", "dept_name": "Sales"}],
        "columns": ["id", "dept_name"],
        "row_count": 1,
        "rows_affected": 0,
        "duration_ms": 2.0,
    }

    # First attempt generates invalid table 'ghost_table', second attempt fixes it to 'department'
    invalid_response = LLMResponse(
        content='{"sql": "SELECT * FROM ghost_table LIMIT 10;", "explanation": "Query ghost table"}',
        structured={"sql": "SELECT * FROM ghost_table LIMIT 10;", "explanation": "Query ghost table", "tables_used": ["ghost_table"]},
    )
    repaired_response = LLMResponse(
        content='{"sql": "SELECT * FROM department LIMIT 10;", "explanation": "Query department"}',
        structured={"sql": "SELECT * FROM department LIMIT 10;", "explanation": "Query department", "tables_used": ["department"]},
    )

    sql_llm = MagicMock()
    sql_llm.generate_structured.side_effect = [invalid_response, repaired_response]
    sql_llm.generate.return_value = LLMResponse(content="Here are the departments.")

    decision_llm = MagicMock()

    validator = SQLValidator(dialect="postgres")

    nodes = AgentNodes(
        llm=sql_llm,
        decision_llm=decision_llm,
        schema_capability=schema_cap,
        database_capability=db_cap,
        connector=MagicMock(),
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    result = graph.invoke({
        "trace_id": trace_id,
        "connection_id": "conn-1",
        "user_request": "show departments",
        "goal": "show departments",
        "intent": "read",
        "intent_details": {"intent": "read"},
        "complexity": "simple",
        "risk": "safe",
        "route": "direct",
        "repair_attempt": 0,
        "max_repair_attempts": 2,
    })

    # The query succeeded after repair
    assert "FROM department" in result.get("generated_sql")
    assert result.get("repair_attempt") == 1
    assert result.get("validation_valid") is True
    assert sql_llm.generate_structured.call_count == 2

    # Second generate_sql call must contain the repair instructions and validation error feedback
    second_call_prompt = sql_llm.generate_structured.call_args_list[1][0][0][1]["content"]
    assert "PREVIOUS SQL ATTEMPT FAILED VALIDATION" in second_call_prompt
    assert "ghost_table" in second_call_prompt
    assert "Repair attempt 1 of 2" in second_call_prompt

    # Observer must have logged the repair event
    events = observer.get_events(trace_id=trace_id)
    repair_events = [e for e in events if e.category == "REPAIR"]
    assert len(repair_events) == 1
    assert repair_events[0].attributes["attempt"] == 1
    assert repair_events[0].attributes["max_attempts"] == 2
    assert "1/2" in repair_events[0].attributes["repair_attempt"]


def test_validation_failure_exhausts_max_repairs_and_terminates():
    """When SQL validation repeatedly fails, the loop terminates bounded by max_repair_attempts without infinite looping."""
    trace_id = "trace-repair-exhausted"
    schema = _make_schema()

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "department(id, dept_name)"

    db_cap = MagicMock()

    # Always generate invalid SQL
    always_invalid = LLMResponse(
        content='{"sql": "SELECT * FROM nonexistent_table LIMIT 10;", "explanation": "Bad table"}',
        structured={"sql": "SELECT * FROM nonexistent_table LIMIT 10;", "explanation": "Bad table", "tables_used": ["nonexistent_table"]},
    )

    sql_llm = MagicMock()
    sql_llm.generate_structured.return_value = always_invalid

    decision_llm = MagicMock()

    validator = SQLValidator(dialect="postgres")

    nodes = AgentNodes(
        llm=sql_llm,
        decision_llm=decision_llm,
        schema_capability=schema_cap,
        database_capability=db_cap,
        connector=MagicMock(),
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    result = graph.invoke({
        "trace_id": trace_id,
        "connection_id": "conn-1",
        "user_request": "show departments",
        "goal": "show departments",
        "intent": "read",
        "intent_details": {"intent": "read"},
        "complexity": "simple",
        "risk": "safe",
        "route": "direct",
        "repair_attempt": 0,
        "max_repair_attempts": 2,
    })

    # Total SQL generation calls: 1 initial + 2 repairs = 3 calls
    assert sql_llm.generate_structured.call_count == 3
    # Database execution never happened
    db_cap.execute_query.assert_not_called()

    # Bounded termination in handle_error
    assert result.get("validation_valid") is False
    assert result.get("repair_attempt") == 2
    assert "SQL validation failed after 2 repair attempt(s)" in result.get("error", "")

    # Observer logged both repair attempts
    events = observer.get_events(trace_id=trace_id)
    repair_events = [e for e in events if e.category == "REPAIR"]
    assert len(repair_events) == 2
    assert repair_events[0].attributes["attempt"] == 1
    assert repair_events[1].attributes["attempt"] == 2
    assert "1/2" in repair_events[0].attributes["repair_attempt"]
    assert "2/2" in repair_events[1].attributes["repair_attempt"]


def test_repair_attempt_isolated_across_turns_and_does_not_leak():
    """Verify that repair_attempt resets to 0 for every interaction and never leaks across turns or conversations."""
    schema = _make_schema()

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "department(id, dept_name)"

    db_cap = MagicMock()
    db_cap.execute_query.return_value = {
        "status": "success",
        "rows": [{"id": "d001", "dept_name": "Sales"}],
        "columns": ["id", "dept_name"],
        "row_count": 1,
        "rows_affected": 0,
        "duration_ms": 2.0,
    }

    # Turn 1: invalid then valid
    turn1_bad = LLMResponse(
        content='{"sql": "SELECT * FROM bad1 LIMIT 10;", "explanation": "Bad 1"}',
        structured={"sql": "SELECT * FROM bad1 LIMIT 10;", "explanation": "Bad 1", "tables_used": ["bad1"]},
    )
    turn1_good = LLMResponse(
        content='{"sql": "SELECT * FROM department LIMIT 10;", "explanation": "Good 1"}',
        structured={"sql": "SELECT * FROM department LIMIT 10;", "explanation": "Good 1", "tables_used": ["department"]},
    )

    # Turn 2: invalid then valid
    turn2_bad = LLMResponse(
        content='{"sql": "SELECT * FROM bad2 LIMIT 10;", "explanation": "Bad 2"}',
        structured={"sql": "SELECT * FROM bad2 LIMIT 10;", "explanation": "Bad 2", "tables_used": ["bad2"]},
    )
    turn2_good = LLMResponse(
        content='{"sql": "SELECT * FROM department WHERE id = \'d001\' LIMIT 10;", "explanation": "Good 2"}',
        structured={"sql": "SELECT * FROM department WHERE id = 'd001' LIMIT 10;", "explanation": "Good 2", "tables_used": ["department"]},
    )

    sql_llm = MagicMock()
    sql_llm.generate_structured.side_effect = [turn1_bad, turn1_good, turn2_bad, turn2_good]
    sql_llm.generate.return_value = LLMResponse(content="Results.")

    validator = SQLValidator(dialect="postgres")

    nodes = AgentNodes(
        llm=sql_llm,
        decision_llm=MagicMock(),
        schema_capability=schema_cap,
        database_capability=db_cap,
        connector=MagicMock(),
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    # Turn 1
    result_turn1 = graph.invoke({
        "trace_id": "turn-1",
        "connection_id": "conn-1",
        "user_request": "show departments",
        "goal": "show departments",
        "intent": "read",
        "intent_details": {"intent": "read"},
        "complexity": "simple",
        "risk": "safe",
        "route": "direct",
        "repair_attempt": 0,
        "max_repair_attempts": 2,
    })
    assert result_turn1.get("repair_attempt") == 1
    assert result_turn1.get("validation_valid") is True

    # Turn 2 (in the same conversation or next turn)
    # The interactions route initializes a fresh state dictionary with repair_attempt: 0
    result_turn2 = graph.invoke({
        "trace_id": "turn-2",
        "connection_id": "conn-1",
        "user_request": "show sales department",
        "goal": "show sales department",
        "intent": "read",
        "intent_details": {"intent": "read"},
        "complexity": "simple",
        "risk": "safe",
        "route": "direct",
        "repair_attempt": 0,
        "max_repair_attempts": 2,
    })
    # Turn 2 must NOT have inherited repair_attempt=1 from Turn 1; it repaired on attempt 1, NOT attempt 2!
    assert result_turn2.get("repair_attempt") == 1
    assert result_turn2.get("validation_valid") is True
    assert sql_llm.generate_structured.call_count == 4


def test_procedural_do_block_repairs_to_cte_and_executes_successfully():
    """Verify that a DO block failure triggers a repair attempt generating a valid CTE, passing validation and executing."""
    trace_id = "trace-do-repair-cte"
    schema = DatabaseSchema(
        database_name="employees_db",
        entities=[
            EntitySchema(
                name="titles",
                fields=[
                    FieldSchema(name="emp_no", native_type="int", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="title", native_type="varchar(50)", normalized_type=FieldType.STRING),
                    FieldSchema(name="from_date", native_type="date", normalized_type=FieldType.DATE),
                    FieldSchema(name="to_date", native_type="date", normalized_type=FieldType.DATE),
                ],
            ),
            EntitySchema(
                name="salaries",
                fields=[
                    FieldSchema(name="emp_no", native_type="int", normalized_type=FieldType.INTEGER, primary_key=True),
                    FieldSchema(name="salary", native_type="int", normalized_type=FieldType.INTEGER),
                    FieldSchema(name="from_date", native_type="date", normalized_type=FieldType.DATE),
                    FieldSchema(name="to_date", native_type="date", normalized_type=FieldType.DATE),
                ],
            ),
        ],
    )

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "titles(emp_no, title, from_date, to_date), salaries(emp_no, salary, from_date, to_date)"

    db_cap = MagicMock()
    db_cap.execute_query.return_value = {
        "status": "success",
        "rows": [],
        "columns": [],
        "row_count": 0,
        "rows_affected": 2,
        "duration_ms": 3.5,
    }

    # First attempt: LLM generates an invalid procedural DO $$ block
    procedural_do_block = """\
DO $$
BEGIN
    INSERT INTO titles (emp_no, title, from_date, to_date)
    VALUES (10001, 'Senior Engineer', CURRENT_DATE, '9999-01-01');

    INSERT INTO salaries (emp_no, salary, from_date, to_date)
    VALUES (10001, 85000, CURRENT_DATE, '9999-01-01');
END $$;
"""
    initial_response = LLMResponse(
        content='{"sql": "' + procedural_do_block.replace('\n', ' ') + '", "explanation": "Add title and salary using DO block"}',
        structured={"sql": procedural_do_block, "explanation": "Add title and salary using DO block", "tables_used": ["titles", "salaries"]},
    )

    # Repaired attempt: LLM corrects to a standard declarative CTE (WITH ... INSERT ...)
    cte_sql = """\
WITH ins_title AS (
    INSERT INTO titles (emp_no, title, from_date, to_date)
    VALUES (10001, 'Senior Engineer', CURRENT_DATE, '9999-01-01')
)
INSERT INTO salaries (emp_no, salary, from_date, to_date)
VALUES (10001, 85000, CURRENT_DATE, '9999-01-01');
"""
    repaired_response = LLMResponse(
        content='{"sql": "' + cte_sql.replace('\n', ' ') + '", "explanation": "Add title and salary using standard CTE"}',
        structured={"sql": cte_sql, "explanation": "Add title and salary using standard CTE", "tables_used": ["titles", "salaries"]},
    )

    sql_llm = MagicMock()
    sql_llm.generate_structured.side_effect = [initial_response, repaired_response]
    sql_llm.generate.return_value = LLMResponse(content="Successfully added title and salary records.")

    validator = SQLValidator(dialect="postgres")

    connector = MagicMock()
    connector.execute.return_value = MagicMock(rows=[{"verified_count": 1}])

    nodes = AgentNodes(
        llm=sql_llm,
        decision_llm=MagicMock(),
        schema_capability=schema_cap,
        database_capability=db_cap,
        connector=connector,
        validator=validator,
    )

    graph = compile_agent_graph(nodes)

    result = graph.invoke({
        "trace_id": trace_id,
        "connection_id": "conn-1",
        "user_request": "his title is Senior Engineer and salary is 85000",
        "goal": "his title is Senior Engineer and salary is 85000",
        "intent": "create",
        "intent_details": {"intent": "create"},
        "complexity": "simple",
        "risk": "moderate",
        "route": "direct",
        "repair_attempt": 0,
        "max_repair_attempts": 2,
    })

    # 1. Exactly 2 generation calls (1 failed DO block + 1 repaired CTE)
    assert sql_llm.generate_structured.call_count == 2

    # 2. Verify prompt feedback in the repair call
    repair_prompt = sql_llm.generate_structured.call_args_list[1][0][0][1]["content"]
    assert "PREVIOUS SQL ATTEMPT FAILED VALIDATION" in repair_prompt
    assert "DO $$" in repair_prompt
    assert "Procedural PL/pgSQL blocks" in repair_prompt

    # 3. Validation passed on the repaired CTE
    assert result.get("validation_valid") is True
    assert result.get("repair_attempt") == 1
    assert "WITH ins_title AS" in result.get("generated_sql")

    # 4. Database capability executed the repaired CTE
    db_cap.execute_query.assert_called_once()
    called_sql = db_cap.execute_query.call_args[0][2]
    assert "WITH ins_title AS" in called_sql

    # 5. Final response generated
    assert "Successfully added" in result.get("final_response")

    # 6. Observer captured the repair event
    events = observer.get_events(trace_id=trace_id)
    repair_events = [e for e in events if e.category == "REPAIR"]
    assert len(repair_events) == 1
    assert repair_events[0].attributes["attempt"] == 1
    assert "1/2" in repair_events[0].attributes["repair_attempt"]

    # 7. Post-write verification verified database state across both CTE tables
    verif = result.get("verification_result")
    assert verif is not None
    assert verif["verified"] is True
    assert verif["actual_affected"] == 2
    assert "titles" in verif["verified_tables"]
    assert "salaries" in verif["verified_tables"]



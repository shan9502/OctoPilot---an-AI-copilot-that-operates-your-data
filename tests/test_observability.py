"""Tests for containerized terminal logging and observability across the agent lifecycle."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.agent.observer import (
    AgentEvent,
    AgentObserver,
    current_trace_id,
    observer,
    summarize_payload,
)
from app.capabilities.safety import ReadAndValidateCapability
from app.connectors.base import DatabaseConnector, QueryResult
from app.llm.base import LLMResponse
from app.schema.models import DatabaseSchema, EntitySchema, FieldSchema, FieldType


class MockConnector(DatabaseConnector):
    def __init__(self, rows: list[dict] | None = None) -> None:
        self.rows = rows or []

    def connect(self, metadata: dict) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def test_connection(self) -> bool:
        return True

    def discover_schema(self) -> DatabaseSchema:
        return DatabaseSchema(database_name="test_db")

    def execute(self, sql: str, **kwargs) -> QueryResult:
        sql_u = sql.upper()
        if "COUNT(*)" in sql_u:
            return QueryResult(columns=["c"], rows=[{"c": len(self.rows)}], row_count=1)
        if sql_u.startswith("SELECT"):
            return QueryResult(columns=["id", "name"], rows=self.rows, row_count=len(self.rows))
        return QueryResult(columns=[], rows=[], rows_affected=len(self.rows))

    def begin_transaction(self) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass

    @property
    def is_connected(self) -> bool:
        return True


def test_summarize_payload():
    """Verify that payloads are sanitized and truncated into a single line."""
    short = "   simple request   "
    assert summarize_payload(short, max_length=50) == "simple request"

    long_payload = "SELECT * FROM very_large_table WHERE status = 'active' AND created_at > '2026-01-01' ORDER BY id DESC LIMIT 500"
    summarized = summarize_payload(long_payload, max_length=40)
    assert len(summarized) <= 40
    assert summarized.endswith("...")
    assert "\n" not in summarized


def test_agent_event_formatting():
    """Verify formatted log line contains category badge, trace_id, event, and structured attributes."""
    event = AgentEvent(
        category="ROUTER",
        trace_id="a1b2c3d4",
        event="decision",
        attributes={
            "intent": "delete",
            "complexity": "simple",
            "risk": "high",
            "route": "approval",
            "duration_ms": 12.345,
            "is_safe": False,
        },
    )
    line = event.to_log_line()
    assert "[ROUTER]    " in line
    assert "trace_id=a1b2c3d4" in line
    assert "event=decision" in line
    assert "intent=delete" in line
    assert "complexity=simple" in line
    assert "risk=high" in line
    assert "route=approval" in line
    assert "duration_ms=12.3" in line
    assert "is_safe=False" in line


def test_otel_record_representation():
    """Verify conversion to standard OpenTelemetry LogRecord representation."""
    event = AgentEvent(
        category="SAFETY",
        trace_id="trace-99",
        event="assessment",
        attributes={"op": "DELETE", "target": "department", "safe": True},
        level="INFO",
    )
    otel = event.to_otel_record()
    assert otel["trace_id"] == "trace-99"
    assert otel["severity_text"] == "INFO"
    assert otel["attributes"]["event.category"] == "SAFETY"
    assert otel["attributes"]["event.name"] == "assessment"
    assert otel["attributes"]["target"] == "department"
    assert otel["attributes"]["safe"] is True


def test_observer_lifecycle_events():
    """Verify all lifecycle events are emitted and captured in history with trace ID."""
    obs = AgentObserver(max_history=50)
    trace = "tx-12345"

    obs.log_request(connection_id="conn-1", message="delete dept marketing", trace_id=trace)
    obs.log_routing(intent="delete", complexity="simple", risk="high", route="approval", trace_id=trace)
    obs.log_skills(skills=["delete_records"], tools=["delete_record", "validate_sql"], trace_id=trace)
    obs.log_state(node="get_schema", iteration=1, trace_id=trace)
    obs.log_transition(from_node="get_schema", to_node="understand_intent", trace_id=trace)
    obs.log_model_call(provider="gemini", model="gemini-3.8-flash", call_type="structured", latency_ms=250.0, trace_id=trace)
    obs.log_tool(tool="read_and_validate", action="analyze_and_read", target="department", duration_ms=8.0, trace_id=trace)
    obs.log_validation(valid=True, operation="DELETE", tables=["department"], trace_id=trace)
    obs.log_safety(operation="DELETE", target_table="department", pre_read_count=1, risk="safe", is_safe=True, trace_id=trace)
    obs.log_confirmation(approval_id="appr-1", decision="approve", trace_id=trace)
    obs.log_database(connection_id="conn-1", operation="DELETE", target_table="department", rows_affected=1, duration_ms=5.0, trace_id=trace)
    obs.log_verification(operation="DELETE", expected=1, actual=1, verified=True, trace_id=trace)
    obs.log_retry(node="gemini_call", attempt=1, max_attempts=3, reason="rate_limited", trace_id=trace)
    obs.log_error(node="test_node", error_type="ValueError", message="something broke", trace_id=trace)
    obs.log_status(status="completed", duration_ms=500.0, trace_id=trace)

    events = obs.get_events(trace_id=trace)
    assert len(events) == 15

    categories = [e.category for e in events]
    assert categories == [
        "REQUEST",
        "ROUTER",
        "SKILL",
        "STATE",
        "TRANSITION",
        "MODEL",
        "TOOL",
        "VALIDATOR",
        "SAFETY",
        "CONFIRM",
        "DATABASE",
        "VERIFY",
        "RETRY",
        "ERROR",
        "STATUS",
    ]


def test_observer_listener_callback():
    """Verify listener receives real-time emitted events."""
    obs = AgentObserver()
    captured = []
    obs.add_listener(lambda ev: captured.append(ev))

    obs.log_request(connection_id="conn-2", message="show departments", trace_id="trace-abc")
    assert len(captured) == 1
    assert captured[0].category == "REQUEST"
    assert captured[0].trace_id == "trace-abc"


def test_agent_graph_execution_emits_lifecycle_logs():
    """End-to-end graph run verifies automatic emission of state transitions, tools, and validations."""
    observer.clear()
    trace_id = "test-e2e-flow"
    current_trace_id.set(trace_id)

    schema = DatabaseSchema(
        database_name="employees",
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
    connector = MockConnector(rows=[{"id": "d001", "dept_name": "Sales"}])

    schema_cap = MagicMock()
    schema_cap.get_schema.return_value = schema
    schema_cap.get_schema_context.return_value = "TABLE: employees.department"

    db_cap = MagicMock()
    validator = MagicMock()
    validator.validate.return_value = MagicMock(
        valid=True, errors=[], warnings=[], operation="DELETE", tables_referenced=["employees.department"],
        requires_confirmation=True, confirmation_reason="Delete operation", normalized_sql=None,
    )

    llm = MagicMock()
    llm.generate.return_value = LLMResponse(content="I'm ready to delete Sales.")
    llm.generate_structured.return_value = LLMResponse(
        content="",
        structured={"sql": "DELETE FROM employees.department WHERE id = 'd001'", "explanation": "delete sales"},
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
        "trace_id": trace_id,
        "connection_id": "conn-test",
        "user_request": "delete department Sales",
        "goal": "delete department Sales",
        "intent": "delete",
        "complexity": "simple",
        "risk": "high",
        "route": "approval",
        "retry_count": 0,
    })

    assert result.get("approval", {}).get("required") is True

    # Inspect captured observer events for this trace
    events = observer.get_events(trace_id=trace_id)
    categories = [e.category for e in events]

    # Verify key lifecycle stages were logged
    assert "STATE" in categories        # e.g., get_schema, understand_intent, generate_sql, validate_sql
    assert "TRANSITION" in categories   # conditional edges routed
    assert "VALIDATOR" in categories    # AST validator logged
    assert "TOOL" in categories         # tool execution
    assert "SAFETY" in categories       # Read & Validate assessment

    # Find the safety assessment event
    safety_events = [e for e in events if e.category == "SAFETY"]
    assert len(safety_events) >= 1
    assert safety_events[0].attributes["safe"] is True
    assert safety_events[0].attributes["pre_read"] == 1

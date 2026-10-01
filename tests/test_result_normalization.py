"""Regression tests for database result normalization, error separation, and verified result fallback.

Tests verify:
1. All database-native Python types (DATE, TIMESTAMP, TIMESTAMPTZ, NUMERIC/DECIMAL, UUID, BYTES, NULL)
   are normalized to JSON-safe, LLM-safe types at the connector boundary.
2. Multiple records for the same person, including employment history and tenure records.
3. Successful SQL execution is never reported as a failure if downstream persistence or formatting fails.
4. Tool errors and LLM errors are preserved separately.
5. Raw execution, normalized result, verification, and response generation errors are logged separately.
6. When LLM response generation fails on a successful query, verified database results are returned.
"""

from __future__ import annotations

import datetime
from decimal import Decimal
import json
import math
from typing import Any
import uuid

import pytest

from app.agent.nodes import AgentNodes, format_verified_result
from app.agent.observer import AgentObserver
from app.capabilities.database import DatabaseCapability
from app.connectors.base import DatabaseConnector, QueryResult
from app.connectors.normalization import normalize_row, normalize_rows, normalize_value
from app.schema.models import DatabaseSchema


# ── 1. Unit Tests for Normalization Layer ──────────────────────────────────────


def test_normalize_primitives():
    assert normalize_value(None) is None
    assert normalize_value(True) is True
    assert normalize_value(False) is False
    assert normalize_value(42) == 42
    assert normalize_value(3.14) == 3.14
    assert normalize_value("test string") == "test string"
    assert normalize_value(float("nan")) is None
    assert normalize_value(float("inf")) is None


def test_normalize_dates_and_times():
    # DATE
    d = datetime.date(1985, 3, 26)
    assert normalize_value(d) == "1985-03-26"

    # TIMESTAMP
    dt = datetime.datetime(2023, 10, 15, 8, 30, 45)
    assert normalize_value(dt) == "2023-10-15T08:30:45"

    # TIMESTAMPTZ
    tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    dt_tz = datetime.datetime(2023, 10, 15, 8, 30, 45, tzinfo=tz)
    assert normalize_value(dt_tz) == "2023-10-15T08:30:45+05:30"

    # TIME
    t = datetime.time(14, 25, 0)
    assert normalize_value(t) == "14:25:00"

    # TIMEDELTA
    td = datetime.timedelta(days=7, hours=3)
    assert "7 days" in normalize_value(td)


def test_normalize_decimals():
    # Whole decimal -> int
    assert normalize_value(Decimal("116058.00")) == 116058
    assert isinstance(normalize_value(Decimal("116058.00")), int)

    # Fractional decimal -> float
    assert normalize_value(Decimal("123.45")) == 123.45
    assert isinstance(normalize_value(Decimal("123.45")), float)

    # Zero decimal
    assert normalize_value(Decimal("0.00")) == 0

    # Special decimals
    assert normalize_value(Decimal("NaN")) is None
    assert normalize_value(Decimal("Infinity")) is None


def test_normalize_uuid_and_bytes():
    # UUID
    u = uuid.UUID("12345678-1234-5678-1234-567812345678")
    assert normalize_value(u) == "12345678-1234-5678-1234-567812345678"

    # UTF-8 text bytes
    assert normalize_value(b"plain text bytes") == "plain text bytes"

    # Raw binary bytes -> hex string
    binary = b"\xde\xad\xbe\xef"
    assert normalize_value(binary) == "\\xdeadbeef"

    # Bytearray with non-UTF8 binary -> hex
    assert normalize_value(bytearray(b"\xfe\xff")) == "\\xfeff"
    assert normalize_value(memoryview(b"abc")) == "abc"


def test_normalize_nested_collections():
    data = {
        "user_id": uuid.UUID("a0000000-0000-0000-0000-000000000001"),
        "active": True,
        "hire_date": datetime.date(1988, 2, 27),
        "history": [
            {
                "from_date": datetime.date(1988, 2, 27),
                "to_date": datetime.date(9999, 1, 1),
                "salary": Decimal("75000.50"),
                "bonus": None,
            }
        ],
    }
    normalized = normalize_value(data)

    # Must be 100% JSON-serializable
    dumped = json.dumps(normalized)
    loaded = json.loads(dumped)
    assert loaded["hire_date"] == "1988-02-27"
    assert loaded["history"][0]["to_date"] == "9999-01-01"
    assert loaded["history"][0]["salary"] == 75000.5
    assert loaded["history"][0]["bonus"] is None


# ── 2. Connector & QueryResult Boundary Tests ─────────────────────────────────


def test_query_result_normalizes_and_preserves_raw_rows():
    raw_data = [
        {
            "id": 43624,
            "first_name": "Tokuyasu",
            "last_name": "Pesch",
            "birth_date": datetime.date(1953, 11, 14),
            "hire_date": datetime.date(1985, 3, 26),
            "salary": Decimal("116058.00"),
            "token": b"\xab\xcd",
        }
    ]

    result = QueryResult(
        columns=["id", "first_name", "last_name", "birth_date", "hire_date", "salary", "token"],
        rows=raw_data,
    )

    # raw_rows preserves database-native types
    assert isinstance(result.raw_rows[0]["birth_date"], datetime.date)
    assert isinstance(result.raw_rows[0]["salary"], Decimal)

    # rows is normalized and JSON safe
    assert result.rows[0]["birth_date"] == "1953-11-14"
    assert result.rows[0]["hire_date"] == "1985-03-26"
    assert result.rows[0]["salary"] == 116058
    assert result.rows[0]["token"] == "\\xabcd"

    # json.dumps does not raise TypeError
    json_output = json.dumps(result.rows)
    assert "1985-03-26" in json_output


def test_employment_history_multiple_records():
    """Simulate queries returning multiple records for the same person (employment history)."""
    employment_records = [
        {
            "employee_id": 43624,
            "department": "Sales",
            "from_date": datetime.date(1985, 3, 26),
            "to_date": datetime.date(9999, 1, 1),
            "title": "Senior Staff",
            "current_salary": Decimal("130000.00"),
        },
        {
            "employee_id": 415619,
            "department": "Sales",
            "from_date": datetime.date(1995, 9, 14),
            "to_date": datetime.date(9999, 1, 1),
            "title": "Staff",
            "current_salary": Decimal("92000.00"),
        },
    ]

    normalized = normalize_rows(employment_records)
    assert len(normalized) == 2
    assert normalized[0]["from_date"] == "1985-03-26"
    assert normalized[0]["to_date"] == "9999-01-01"
    assert normalized[0]["current_salary"] == 130000
    assert normalized[1]["from_date"] == "1995-09-14"
    assert normalized[1]["current_salary"] == 92000

    # Ensure JSON serializability
    assert json.dumps(normalized)


# ── 3. Database Capability & Isolation Tests ───────────────────────────────────


class DummyConnector(DatabaseConnector):
    def __init__(self, result: QueryResult) -> None:
        self._result = result

    def connect(self, connection_metadata: dict) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def test_connection(self) -> bool:
        return True

    def discover_schema(self) -> DatabaseSchema:
        raise NotImplementedError

    def execute(self, sql: str, **kwargs: Any) -> QueryResult:
        return self._result

    def begin_transaction(self) -> None:
        pass

    def commit(self) -> None:
        pass

    def rollback(self) -> None:
        pass

    @property
    def is_connected(self) -> bool:
        return True


class BrokenRepo:
    """Mock repository that throws an exception during complete()."""

    def create(self, **kwargs: Any) -> Any:
        class DummyExecution:
            id = "exec_123"

        return DummyExecution()

    def complete(self, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Disk full / serialization failure in audit log")


def test_successful_sql_never_fails_due_to_repo_error():
    """Ensure successful SQL execution is never reported as a database failure because repo logging failed."""
    connector = DummyConnector(
        QueryResult(
            columns=["id", "hire_date"],
            rows=[{"id": 43624, "hire_date": datetime.date(1985, 3, 26)}],
            row_count=1,
        )
    )
    repo = BrokenRepo()
    cap = DatabaseCapability(repo)  # type: ignore[arg-type]

    result = cap.execute_query(connector, "conn_1", "SELECT id, hire_date FROM emp")

    # Status must STILL be success, NOT error!
    assert result["status"] == "success"
    assert result["row_count"] == 1
    assert result["rows"][0]["hire_date"] == "1985-03-26"
    assert "raw_rows" in result


# ── 4. Error Separation & Observer Logging Tests ───────────────────────────────


def test_observer_separate_logging():
    observer = AgentObserver()
    events = []
    observer.add_listener(events.append)

    # Log raw execution
    observer.log_raw_execution(
        connection_id="conn_test",
        row_count=2,
        columns=["id", "birth_date"],
        raw_rows=[{"id": 1, "birth_date": datetime.date(1980, 1, 1)}],
        trace_id="trace_1",
    )

    # Log normalized result
    observer.log_normalized_result(
        connection_id="conn_test",
        row_count=2,
        columns=["id", "birth_date"],
        rows=[{"id": 1, "birth_date": "1980-01-01"}],
        trace_id="trace_1",
    )

    # Log response error
    observer.log_response_error(
        error_type="RateLimitError",
        message="LLM tokens exceeded",
        trace_id="trace_1",
    )

    event_names = [e.event for e in events]
    categories = [e.category for e in events]

    assert "result" in event_names
    assert "llm_failed" in event_names
    assert "RAW_EXEC" in categories
    assert "NORMALIZED" in categories
    assert "RESPONSE_ERR" in categories


# ── 5. Response Fallback Formatting on LLM Failure ────────────────────────────


def test_format_verified_result_single_row():
    columns = ["id", "name", "hire_date", "salary"]
    rows = [{"id": 43624, "name": "Tokuyasu Pesch", "hire_date": "1985-03-26", "salary": 116058}]
    formatted = format_verified_result(columns, rows)

    assert "Here is the verified record" in formatted
    assert "- **name**: Tokuyasu Pesch" in formatted
    assert "- **hire_date**: 1985-03-26" in formatted
    assert "- **salary**: 116058" in formatted


def test_format_verified_result_multiple_rows_table():
    columns = ["id", "title", "from_date", "to_date"]
    rows = [
        {"id": 43624, "title": "Staff", "from_date": "1985-03-26", "to_date": "1992-03-26"},
        {"id": 43624, "title": "Senior Staff", "from_date": "1992-03-26", "to_date": "9999-01-01"},
    ]
    formatted = format_verified_result(columns, rows)

    assert "| id | title | from_date | to_date |" in formatted
    assert "| Staff |" in formatted
    assert "| Senior Staff |" in formatted


class FailingLLM:
    def generate(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("API quota exceeded")


def test_generate_response_returns_verified_data_on_llm_failure():
    """If LLM generation fails, return the verified database result rather than a generic failure message."""
    nodes = AgentNodes(
        llm=FailingLLM(),  # type: ignore[arg-type]
        schema_capability=None,  # type: ignore[arg-type]
        database_capability=None,  # type: ignore[arg-type]
        connector=None,  # type: ignore[arg-type]
        validator=None,  # type: ignore[arg-type]
    )

    state = {
        "execution_result": {
            "status": "success",
            "columns": ["first_name", "last_name", "hire_date"],
            "rows": [{"first_name": "Tokuyasu", "last_name": "Pesch", "hire_date": "1985-03-26"}],
            "row_count": 1,
            "rows_affected": 0,
        },
        "intent": "read",
        "user_request": "Get me some details about Tokuyasu Pesch",
        "generated_sql": "SELECT first_name, last_name, hire_date FROM employees.employee ...",
    }

    result = nodes.generate_response(state)

    # It returned the verified database data
    assert "Tokuyasu" in result["final_response"]
    assert "Pesch" in result["final_response"]
    assert "1985-03-26" in result["final_response"]
    # It preserved the LLM error separately
    assert "API quota exceeded" in result["llm_error"]
    assert "API quota exceeded" in result["response_generation_error"]

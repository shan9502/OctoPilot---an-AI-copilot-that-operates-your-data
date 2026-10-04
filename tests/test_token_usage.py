"""Tests for token usage tracking and exposure in /interactions API."""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agent.runtime import Complexity, Risk, Route, RuntimeAssessment
from app.api.routes.interactions import create_interaction_routes
from app.api.schemas.api_schemas import (
    TokenUsageDetail,
)
from app.conversation import ConversationService
from app.llm.base import LLMResponse
from app.llm.tracker import TokenTracker, active_token_tracker, record_response_tokens
from app.storage.models import init_db
from app.storage.repositories import (
    ApprovalRepository,
    ConnectionRepository,
    ConversationRepository,
    ExecutionRepository,
    SchemaRepository,
)


def test_token_tracker_unit():
    tracker = TokenTracker()
    assert tracker.get_current_usage().total_tokens == 0

    tracker.record(model="test-model", input_tokens=100, output_tokens=50)
    tracker.record(model="test-model-2", input_tokens=20, output_tokens=30, total_tokens=50)

    usage = tracker.get_current_usage()
    assert usage.input_tokens == 120
    assert usage.output_tokens == 80
    assert usage.total_tokens == 200

    envelope = tracker.to_interaction_token_usage(
        conversation_total=TokenUsageDetail(input_tokens=300, output_tokens=150, total_tokens=450)
    )
    assert envelope.current_interaction.total_tokens == 200
    assert envelope.conversation_total.total_tokens == 450
    assert len(envelope.model_calls) == 2
    assert envelope.model_calls[0].model == "test-model"


def test_record_response_tokens_and_deduplication():
    tracker = TokenTracker()
    token = active_token_tracker.set(tracker)
    try:
        res = LLMResponse(
            content="test",
            model="llama-3.3-70b-versatile",
            usage={"prompt_tokens": 40, "completion_tokens": 15, "total_tokens": 55},
        )
        record_response_tokens(res)
        assert len(tracker.calls) == 1
        assert tracker.calls[0].input_tokens == 40
        assert tracker.calls[0].output_tokens == 15
        assert tracker.calls[0].total_tokens == 55

        # Duplicate recording on same response object must be skipped
        record_response_tokens(res)
        assert len(tracker.calls) == 1
    finally:
        active_token_tracker.reset(token)


def test_conversation_repo_accumulate_tokens(tmp_path):
    sf = init_db(str(tmp_path / "conv_tokens.db"))
    conv_repo = ConversationRepository(sf)

    conv = conv_repo.create("conn-1")
    assert conv.total_input_tokens == 0
    assert conv.total_output_tokens == 0
    assert conv.total_tokens == 0

    # Turn 1
    updated = conv_repo.add_token_usage(conv.id, input_tokens=100, output_tokens=50, total_tokens=150)
    assert updated.total_input_tokens == 100
    assert updated.total_output_tokens == 50
    assert updated.total_tokens == 150

    # Turn 2
    updated2 = conv_repo.add_token_usage(conv.id, input_tokens=80, output_tokens=40, total_tokens=120)
    assert updated2.total_input_tokens == 180
    assert updated2.total_output_tokens == 90
    assert updated2.total_tokens == 270


def test_interactions_api_exposes_token_usage_and_accumulates(tmp_path):
    sf = init_db(str(tmp_path / "app_tokens.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)
    exec_repo = ExecutionRepository(sf)
    schema_repo = SchemaRepository(sf)

    connection = conn_repo.create(name="Postgres DB", database_type="postgresql", connection_metadata={})

    # Save a dummy schema
    schema_repo.save(
        connection_id=connection.id,
        schema_json={"tables": [{"name": "departments", "columns": [{"name": "id", "type": "int"}, {"name": "name", "type": "varchar"}]}]},
    )

    class MockModelProvider:
        def generate(self, messages, **kwargs):
            return LLMResponse(
                content="Here is the response.",
                model="test-llm",
                usage={"prompt_tokens": 60, "completion_tokens": 25, "total_tokens": 85},
            )

        def generate_structured(self, messages, response_model, **kwargs):
            # For intent or SQL structured responses
            model_name = getattr(response_model, "__name__", "")
            if "Intent" in model_name:
                data = {"intent": "read", "ambiguities": [], "target_entities": ["departments"]}
            else:
                data = {"sql": "SELECT * FROM departments", "explanation": "List all departments"}
            return LLMResponse(
                content="",
                structured=data,
                model="test-llm",
                usage={"prompt_tokens": 100, "completion_tokens": 40, "total_tokens": 140},
            )

    llm = MockModelProvider()
    conv_service = ConversationService(conv_repo, llm)

    mock_services = MagicMock()
    mock_services.llm = llm
    mock_services.conversations = conv_service
    mock_services.conversation_repo = conv_repo
    mock_services.approvals = appr_repo
    mock_services.execution_repo = exec_repo
    mock_services.schema_capability = MagicMock()
    mock_services.schema_capability.get_schema.return_value = {
        "tables": [{"name": "departments", "columns": [{"name": "id", "type": "int"}, {"name": "name", "type": "varchar"}]}]
    }
    mock_services.database_capability = MagicMock()
    mock_services.database_capability.execute_query.return_value = {
        "status": "success",
        "rows_affected": 2,
        "rows": [{"id": 1, "name": "HR"}, {"id": 2, "name": "IT"}],
    }
    mock_services.safety_capability = MagicMock()
    mock_services.safety_capability.analyze_and_read.return_value = MagicMock(
        operation="SELECT",
        target_table="departments",
        affected_count=2,
        dependent_records={},
        risk_assessment="low",
        is_safe_to_proceed=True,
        validation_errors=[],
        to_dict=dict,
    )
    mock_services.safety_capability.verify_execution.return_value = {
        "verified": True,
        "status": "success",
        "actual_affected": 2,
    }
    mock_services.validator = MagicMock()
    mock_services.validator.validate.return_value = MagicMock(
        valid=True,
        operation="SELECT",
        tables_referenced=["departments"],
        errors=[],
        normalized_sql="SELECT * FROM departments",
    )
    mock_services.get_connector.return_value = MagicMock()
    mock_services.get_connection_metadata.return_value = {}

    # Runtime assess mock
    mock_services.runtime.assess.return_value = RuntimeAssessment(
        intent="read",
        complexity=Complexity.SIMPLE,
        risk=Risk.SAFE,
        route=Route.DIRECT,
    )
    mock_services.runtime.build_context.return_value = {
        "capabilities": ["schema", "database"],
        "skills": ["sql_select"],
        "tools": ["database_capability"],
    }

    app = FastAPI()
    app.include_router(create_interaction_routes(mock_services))
    client = TestClient(app)

    # 1. Turn 1
    resp1 = client.post(
        "/interactions",
        json={"connection_id": connection.id, "message": "show all departments"},
    )
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()

    assert "token_usage" in data1
    tu1 = data1["token_usage"]
    assert "current_interaction" in tu1
    assert "conversation_total" in tu1
    assert "model_calls" in tu1

    curr1 = tu1["current_interaction"]
    assert curr1["input_tokens"] > 0
    assert curr1["output_tokens"] > 0
    assert curr1["total_tokens"] == curr1["input_tokens"] + curr1["output_tokens"]

    total1 = tu1["conversation_total"]
    # Turn 1: conversation_total matches current_interaction
    assert total1["input_tokens"] == curr1["input_tokens"]
    assert total1["output_tokens"] == curr1["output_tokens"]
    assert total1["total_tokens"] == curr1["total_tokens"]

    conv_id = data1["conversation_id"]

    # Also check technical_details has the same token_usage structure
    assert data1["technical_details"]["token_usage"] is not None
    assert data1["technical_details"]["token_usage"]["current_interaction"]["total_tokens"] == curr1["total_tokens"]

    # 2. Turn 2 in the same conversation
    resp2 = client.post(
        "/interactions",
        json={"connection_id": connection.id, "conversation_id": conv_id, "message": "list them again"},
    )
    assert resp2.status_code == 200, resp2.text
    data2 = resp2.json()

    tu2 = data2["token_usage"]
    curr2 = tu2["current_interaction"]
    total2 = tu2["conversation_total"]

    assert curr2["total_tokens"] > 0
    # Cumulative total after Turn 2 must equal Turn 1 + Turn 2
    assert total2["input_tokens"] == curr1["input_tokens"] + curr2["input_tokens"]
    assert total2["output_tokens"] == curr1["output_tokens"] + curr2["output_tokens"]
    assert total2["total_tokens"] == curr1["total_tokens"] + curr2["total_tokens"]


def test_cancelled_approval_interaction_has_token_usage(tmp_path):
    sf = init_db(str(tmp_path / "cancel_tokens.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Postgres DB", database_type="postgresql", connection_metadata={})
    conv = conv_repo.create(connection.id)
    appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql="DELETE FROM users WHERE id = 1",
        user_facing_description="Delete user",
    )

    class SummaryLLM:
        def generate(self, messages, **kwargs):
            return LLMResponse(
                content="Cancellation recorded.",
                model="summary-llm",
                usage={"prompt_tokens": 30, "completion_tokens": 10, "total_tokens": 40},
            )

    llm = SummaryLLM()
    conv_service = ConversationService(conv_repo, llm)

    mock_services = MagicMock()
    mock_services.conversations = conv_service
    mock_services.conversation_repo = conv_repo
    mock_services.approvals = appr_repo
    mock_services.get_connector.return_value = MagicMock()

    app = FastAPI()
    app.include_router(create_interaction_routes(mock_services))
    client = TestClient(app)

    resp = client.post(
        "/interactions",
        json={"connection_id": connection.id, "conversation_id": conv.id, "message": "no, cancel that"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "token_usage" in data
    assert data["token_usage"]["current_interaction"]["total_tokens"] == 40
    assert data["token_usage"]["conversation_total"]["total_tokens"] == 40
    assert data["technical_details"]["approval_status"] == "cancelled"


def test_services_container_has_conversation_repo_and_accumulates_tokens(tmp_path):
    from app.config import get_settings
    from app.services import create_services

    settings = get_settings()
    settings.sqlite_db_path = str(tmp_path / "services_test.db")
    s = create_services(settings)

    assert hasattr(s, "conversation_repo")
    assert s.conversation_repo is not None

    conn = s.connection_repo.create(name="Live PG", database_type="postgresql", connection_metadata={})
    conv = s.conversation_repo.create(conn.id)
    assert conv.total_tokens == 0

    c1 = s.conversation_repo.add_token_usage(conv.id, input_tokens=100, output_tokens=50, total_tokens=150)
    assert c1.total_tokens == 150

    c2 = s.conversation_repo.add_token_usage(conv.id, input_tokens=200, output_tokens=100, total_tokens=300)
    assert c2.total_tokens == 450

    fetched = s.conversation_repo.get(conv.id)
    assert fetched.total_tokens == 450


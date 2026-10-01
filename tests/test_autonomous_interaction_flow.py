"""Integration tests for autonomous ID handling, human-like responses, and chat continuity approvals."""

from __future__ import annotations

from unittest.mock import MagicMock

from app.agent.nodes import AgentNodes
from app.agent.state import AgentState
from app.conversation import ConversationService
from app.llm.base import LLMResponse
from app.storage.models import init_db
from app.storage.repositories import (
    ApprovalRepository,
    ConnectionRepository,
    ConversationRepository,
)


class MockLLM:
    """Mock LLM simulating intent classification with internal ID ambiguity."""

    def __init__(self, responses: dict | None = None) -> None:
        self.responses = responses or {}

    def generate(self, messages, **kwargs):
        return LLMResponse(content="I've added the Digital Marketing department for you.")

    def generate_structured(self, messages, response_model, **kwargs):
        # Return structured ambiguity for dept_no
        return LLMResponse(
            content="",
            structured={
                "intent": "clarification",
                "explanation": "Need department identifier",
                "target_entities": ["employees.department"],
                "ambiguities": ["A 4-character ID (dept_no) is required for this new department"],
            },
        )


def test_understand_intent_ignores_internal_id_ambiguity():
    """When LLM returns ID/code requirements, the agent must autonomously classify intent as create."""
    mock_llm = MockLLM()
    nodes = AgentNodes(
        llm=mock_llm,  # type: ignore[arg-type]
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )

    state: AgentState = {
        "connection_id": "conn-1",
        "user_request": "add the department called Digital Marketing",
        "intent": "create",
        "schema_context": "TABLE: employees.department (id char(4), dept_name varchar(40))",
        "conversation_summary": "",
    }

    result = nodes.understand_intent(state)

    # Must NOT stop for clarification! Must resolve to create
    assert result["intent"] == "create"
    assert result["intent_details"]["ambiguities"] == []


def test_handle_approval_generates_polite_human_response():
    """Approval step must generate human-like confirmation request without technical jargon."""
    mock_llm = MagicMock()
    mock_llm.generate.return_value = LLMResponse(
        content="I'm ready to remove the Digital Marketing department for you. Since this will delete records, please reply with 'yes' to proceed or 'cancel' to keep it."
    )

    nodes = AgentNodes(
        llm=mock_llm,
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )

    state: AgentState = {
        "connection_id": "conn-1",
        "user_request": "remove the department called Digital Marketing",
        "intent": "delete",
        "generated_sql": "DELETE FROM employees.department WHERE dept_name = 'Digital Marketing'",
        "confirmation_reason": "Deleting data requires explicit approval.",
    }

    result = nodes.handle_approval(state)

    assert result["approval"]["required"] is True
    assert "Digital Marketing" in result["final_response"]
    assert "SQL" not in result["final_response"]
    assert "WHERE" not in result["final_response"]
    assert "employees.department" not in result["final_response"]


def test_end_to_end_approval_and_chat_continuity(tmp_path):
    """Multi-turn flow: request deletion -> approval required -> user confirms 'yes' -> executed."""
    sf = init_db(str(tmp_path / "flow.db"))
    conn_repo = ConnectionRepository(sf)
    conv_repo = ConversationRepository(sf)
    appr_repo = ApprovalRepository(sf)

    connection = conn_repo.create(name="Test Postgres", database_type="postgresql", connection_metadata={})

    summary_llm = MagicMock()
    summary_llm.generate.return_value = LLMResponse(content="Department Digital Marketing deletion completed.")

    conv_service = ConversationService(conv_repo, summary_llm)

    # 1. Start conversation
    conv = conv_service.begin(connection.id, None)
    assert conv.id is not None

    # 2. Record user request to remove department
    conv_service.record_user(conv.id, "remove the department called Digital Marketing")

    # 3. Create pending approval
    approval = appr_repo.create(
        connection_id=connection.id,
        conversation_id=conv.id,
        proposed_sql="DELETE FROM employees.department WHERE dept_name = 'Digital Marketing'",
        user_facing_description="Remove Digital Marketing department",
    )
    assert approval.status == "pending"

    # Complete first turn with human confirmation message
    conv_service.complete_turn(
        conv,
        "remove the department called Digital Marketing",
        "I'm ready to remove the Digital Marketing department for you. Please reply with 'yes' to proceed or 'cancel' to keep it.",
    )

    # Verify pending approval is associated with conversation and connection
    pending = appr_repo.get_pending(conv.id)
    assert pending is not None
    assert pending.id == approval.id
    assert appr_repo.get_latest_pending_for_connection(connection.id).id == approval.id

    # 4. Next turn: user confirms with "yes please"
    decision = ConversationService.confirmation_decision("yes please")
    assert decision == "approve"

    # Resolve approval
    appr_repo.resolve(approval.id, "approved")
    resolved = appr_repo.get_pending(conv.id)
    assert resolved is None  # no longer pending

    # Complete confirmation turn
    final_summary = conv_service.complete_turn(conv, "yes please", "Done — I've completed that change for you.")
    assert "completed" in final_summary.lower()

    # Verify conversation summary was updated in SQLite
    updated_conv = conv_repo.get(conv.id, connection_id=connection.id)
    assert updated_conv.summary == final_summary

"""Tests for persisted chat context and deferred write confirmation."""

from __future__ import annotations

from app.conversation import ConversationService
from app.llm.base import LLMResponse
from app.storage.models import init_db
from app.storage.repositories import (
    ApprovalRepository,
    ConnectionRepository,
    ConversationRepository,
)


class _SummaryLLM:
    def generate(self, messages, **kwargs):
        return LLMResponse(content="User wants Digital Marketing; deletion awaits confirmation.")


def _repositories(tmp_path):
    sf = init_db(str(tmp_path / "agent.db"))
    connection = ConnectionRepository(sf).create(
        name="Employees", database_type="postgresql", connection_metadata={}
    )
    return connection, ConversationRepository(sf), ApprovalRepository(sf)


def test_conversation_summary_is_persisted_with_turns(tmp_path):
    connection, conversations, _ = _repositories(tmp_path)
    service = ConversationService(conversations, _SummaryLLM())  # type: ignore[arg-type]
    conversation = service.begin(connection.id, None)
    service.record_user(conversation.id, "Remove Digital Marketing")
    summary = service.complete_turn(conversation, "Remove Digital Marketing", "Please confirm.")

    assert summary.startswith("User wants")
    assert conversations.get(conversation.id, connection_id=connection.id).summary == summary


def test_pending_approval_is_scoped_to_a_conversation(tmp_path):
    connection, conversations, approvals = _repositories(tmp_path)
    first = conversations.create(connection.id)
    second = conversations.create(connection.id)
    approval = approvals.create(
        connection_id=connection.id,
        conversation_id=first.id,
        proposed_sql="DELETE FROM employees.department WHERE dept_name = 'Digital Marketing'",
        user_facing_description="Remove Digital Marketing",
    )

    assert approvals.get_pending(first.id).id == approval.id
    assert approvals.get_pending(second.id) is None
    assert approvals.get_latest_pending_for_connection(connection.id).id == approval.id
    assert ConversationService.confirmation_decision("yes") == "approve"
    assert ConversationService.confirmation_decision("cancel") == "cancel"
    assert ConversationService.confirmation_decision("I need more details") is None


def test_confirmation_decision_variations():
    assert ConversationService.confirmation_decision("yes please") == "approve"
    assert ConversationService.confirmation_decision("yes, proceed") == "approve"
    assert ConversationService.confirmation_decision("sure, go ahead") == "approve"
    assert ConversationService.confirmation_decision("confirm deletion") == "approve"
    assert ConversationService.confirmation_decision("do it") == "approve"
    assert ConversationService.confirmation_decision("no thanks") == "cancel"
    assert ConversationService.confirmation_decision("cancel that") == "cancel"
    assert ConversationService.confirmation_decision("don't do it") == "cancel"
    assert ConversationService.confirmation_decision("What tables exist?") is None


def test_interaction_schema_message_and_details_sync():
    from app.api.schemas.api_schemas import (
        InteractionRequest,
        InteractionResponse,
        InteractionTechnicalDetails,
    )

    req = InteractionRequest(connection_id="conn-1", user_message="add digital marketing")
    assert req.message == "add digital marketing"

    res = InteractionResponse(
        connection_id="conn-1",
        conversation_id="conv-1",
        user_message="add digital marketing",
        response="I have added the department for you.",
        technical_details=InteractionTechnicalDetails(
            sql="INSERT INTO dept ...",
            intent="create",
            execution_id="exec-123",
        ),
    )
    assert res.technical_details.sql == "INSERT INTO dept ..."
    assert res.technical_details.intent == "create"
    assert res.technical_details.execution_id == "exec-123"
    dump = res.model_dump()
    assert "technical_details" in dump
    assert "sql" not in dump
    assert "intent" not in dump
    assert "execution_id" not in dump
    assert "execution_result" not in dump


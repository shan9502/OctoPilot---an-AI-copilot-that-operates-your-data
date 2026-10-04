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


def test_recent_dialogue_and_context_string_formatting(tmp_path):
    connection, conversations, _ = _repositories(tmp_path)
    service = ConversationService(conversations, _SummaryLLM())  # type: ignore[arg-type]
    conversation = service.begin(connection.id, None)

    # Simulate Turn 1
    service.record_user(conversation.id, "Who is Tokuyasu Pesch?")
    service.complete_turn(
        conversation,
        "Who is Tokuyasu Pesch?",
        "Tokuyasu Pesch is a Senior Staff Engineer (emp_no: 10002) in Development.",
    )

    # Simulate Turn 2 start (user message recorded)
    service.record_user(conversation.id, "his title is AI engineer and salary is 50000")

    # When retrieving previous dialogue (excluding the current turn message)
    history = service.get_recent_history(conversation.id, exclude_last=True)
    assert len(history) == 2
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Who is Tokuyasu Pesch?"
    assert history[1]["role"] == "assistant"

    dialogue = service.format_recent_dialogue(conversation.id, exclude_last=True)
    assert "User: Who is Tokuyasu Pesch?" in dialogue
    assert "Assistant: Tokuyasu Pesch is a Senior Staff Engineer" in dialogue

    context = service.build_context_string(summary=conversation.summary, dialogue=dialogue)
    assert "Conversation Summary:" in context
    assert "Recent Dialogue:" in context


def test_autonomous_runtime_conversation_aware_intent_and_tool_selection():
    from unittest.mock import MagicMock
    from app.agent.runtime import AutonomousRuntime, ModelRegistry, SkillRegistry, ToolRegistry, default_tool_registry

    mock_knowledge = MagicMock()
    mock_knowledge.get_database_profile.return_value = {}
    mock_knowledge.get_business_context.return_value = {}
    mock_knowledge.get_relevant_schema.return_value = ""
    mock_knowledge.get_database_capabilities.return_value = ["SELECT", "INSERT", "UPDATE"]

    runtime = AutonomousRuntime(
        knowledge=mock_knowledge,
        models=ModelRegistry("gemini-2.5-flash"),
        skills=SkillRegistry(),
        tools=default_tool_registry(),
    )

    # Standalone message without context would be "read"
    standalone = runtime.assess("his title is AI engineer and salary is 50000")
    assert standalone.intent == "read"

    # With conversation context discussing an existing employee, it infers "update"
    context = (
        "Conversation Summary:\nUser previously inspected employee Tokuyasu Pesch (emp_no 10002).\n"
        "Recent Dialogue:\nUser: Who is Tokuyasu Pesch?\nAssistant: Found Tokuyasu Pesch (emp_no 10002)."
    )
    aware = runtime.assess("his title is AI engineer and salary is 50000", conversation_context=context)
    assert aware.intent == "update"
    assert aware.risk.value in ("high", "moderate")


def test_agent_nodes_resolves_anaphora_and_entity_continuation():
    from unittest.mock import MagicMock
    from app.agent.nodes import AgentNodes
    from app.llm.base import LLMResponse

    decision_llm = MagicMock()
    decision_llm.model = "gemini-3.5-flash-lite"
    decision_llm.generate_structured.return_value = LLMResponse(
        structured={
            "intent": "update",
            "explanation": "Update title and salary for Tokuyasu Pesch",
            "target_entities": ["titles", "salaries"],
            "selected_tools": ["update_record", "insert_record", "validate_sql"],
            "resolved_entity": "Tokuyasu Pesch (emp_no: 10002)",
            "ambiguities": [],
        },
        usage={"input_tokens": 120, "output_tokens": 40, "total_tokens": 160},
    )

    nodes = AgentNodes(
        llm=MagicMock(),
        decision_llm=decision_llm,
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )

    state = {
        "user_request": "his title is AI engineer and salary is 50000",
        "conversation_context": (
            "Conversation Summary:\nUser discussed employee Tokuyasu Pesch (emp_no 10002).\n"
            "Recent Dialogue:\nUser: Who is Tokuyasu Pesch?\nAssistant: Tokuyasu Pesch is emp_no 10002."
        ),
        "schema_context": "employees(emp_no, first_name), titles(emp_no, title), salaries(emp_no, salary)",
    }

    updates = nodes.understand_intent(state)  # type: ignore[arg-type]
    assert updates["intent"] == "update"
    assert updates["resolved_entity"] == "Tokuyasu Pesch (emp_no: 10002)"
    assert "update_record" in updates["selected_tools"]
    assert "titles" in updates["intent_details"]["target_entities"]


def test_runtime_assess_and_understand_intent_unified_agreement():
    """Verify that runtime.assess and AgentNodes.understand_intent use the exact same authoritative logic and cannot disagree."""
    from unittest.mock import MagicMock
    from app.agent.nodes import AgentNodes
    from app.agent.runtime import AutonomousRuntime, ModelRegistry, SkillRegistry, default_tool_registry
    from app.llm.base import LLMResponse

    decision_llm = MagicMock()
    decision_llm.model = "gemini-3.5-flash-lite"
    decision_llm.generate_structured.return_value = LLMResponse(
        structured={
            "intent": "create",
            "explanation": "Add title and salary records for newly created employee John Doe",
            "target_entities": ["titles", "salaries"],
            "selected_tools": ["insert_record", "update_record", "validate_sql"],
            "resolved_entity": "John Doe (emp_no: 10045)",
            "ambiguities": [],
        },
        usage={"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
    )

    mock_knowledge = MagicMock()
    mock_knowledge.get_database_profile.return_value = {}
    mock_knowledge.get_business_context.return_value = {}
    mock_knowledge.get_relevant_schema.return_value = "employees, titles, salaries"
    mock_knowledge.get_database_capabilities.return_value = ["SELECT", "INSERT", "UPDATE"]

    runtime = AutonomousRuntime(
        knowledge=mock_knowledge,
        models=ModelRegistry("gemini-2.5-flash"),
        skills=SkillRegistry(),
        tools=default_tool_registry(),
        decision_llm=decision_llm,
    )

    context = (
        "Conversation Summary:\nUser created employee John Doe (emp_no 10045).\n"
        "Recent Dialogue:\nUser: Add an employee John Doe\nAssistant: Added employee John Doe (emp_no: 10045)."
    )

    # 1. Pre-graph assessment uses decision_llm to determine authoritative intent
    assessment = runtime.assess(
        "his title is AI engineer and salary is 50000",
        conversation_context=context,
        schema_context="employees, titles, salaries",
    )
    assert assessment.intent == "create"
    assert assessment.risk.value == "moderate"
    assert assessment.resolved_entity == "John Doe (emp_no: 10045)"
    assert "insert_record" in assessment.selected_tools

    # 2. Inside LangGraph, AgentNodes receives the authoritative intent_details
    nodes = AgentNodes(
        llm=MagicMock(),
        decision_llm=decision_llm,
        schema_capability=MagicMock(),
        database_capability=MagicMock(),
        connector=MagicMock(),
        validator=MagicMock(),
    )

    state = {
        "user_request": "his title is AI engineer and salary is 50000",
        "conversation_context": context,
        "intent": assessment.intent,
        "complexity": assessment.complexity.value,
        "risk": assessment.risk.value,
        "route": assessment.route.value,
        "selected_tools": assessment.selected_tools,
        "resolved_entity": assessment.resolved_entity,
        "intent_details": {
            "intent": assessment.intent,
            "explanation": assessment.explanation,
            "target_entities": assessment.target_entities,
            "selected_tools": assessment.selected_tools,
            "resolved_entity": assessment.resolved_entity,
            "ambiguities": assessment.ambiguities,
        },
    }

    graph_updates = nodes.understand_intent(state)  # type: ignore[arg-type]

    # Pre-graph and in-graph intent MUST be 100% identical and cannot disagree
    assert graph_updates["intent"] == assessment.intent == "create"
    assert graph_updates["selected_tools"] == assessment.selected_tools
    assert graph_updates["resolved_entity"] == assessment.resolved_entity

    # CRITICAL: Decision model executes exactly once; understand_intent reuses its result without a second call
    assert decision_llm.generate_structured.call_count == 1


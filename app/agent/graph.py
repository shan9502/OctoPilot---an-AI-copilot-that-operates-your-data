"""LangGraph agent graph definition.

Wires the agent nodes into a directed graph with conditional edges:

  get_schema → understand_intent → generate_sql → validate_sql → execute_sql → respond
                     ↓ (clarification)                  ↓ (invalid)
               clarification_handler              correction_loop / error
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from app.agent.nodes import AgentNodes
from app.agent.state import AgentState
from app.logging import get_logger

logger = get_logger(__name__)


def build_agent_graph(nodes: AgentNodes) -> StateGraph:
    """Construct and compile the agent workflow graph."""

    graph = StateGraph(AgentState)

    # ── Register nodes ─────────────────────────────────────────────────
    graph.add_node("get_schema", nodes.get_schema_context)
    graph.add_node("understand_intent", nodes.understand_intent)
    graph.add_node("generate_sql", nodes.generate_sql)
    graph.add_node("validate_sql", nodes.validate_sql)
    graph.add_node("execute_sql", nodes.execute_sql)
    graph.add_node("respond", nodes.generate_response)
    graph.add_node("handle_error", nodes.handle_error)
    graph.add_node("handle_clarification", nodes.handle_clarification)
    graph.add_node("handle_approval", nodes.handle_approval)

    # ── Entry ──────────────────────────────────────────────────────────
    graph.set_entry_point("get_schema")

    # ── Edges ──────────────────────────────────────────────────────────
    graph.add_conditional_edges(
        "get_schema",
        _route_after_schema,
        {"continue": "understand_intent", "error": "handle_error"},
    )

    graph.add_conditional_edges(
        "understand_intent",
        _route_after_intent,
        {
            "generate": "generate_sql",
            "clarification": "handle_clarification",
            "error": "handle_error",
        },
    )

    graph.add_conditional_edges(
        "generate_sql",
        _route_after_generation,
        {"validate": "validate_sql", "error": "handle_error"},
    )

    graph.add_conditional_edges(
        "validate_sql",
        _route_after_validation,
        {"execute": "execute_sql", "approval": "handle_approval", "error": "handle_error"},
    )

    graph.add_edge("execute_sql", "respond")
    graph.add_edge("respond", END)
    graph.add_edge("handle_error", END)
    graph.add_edge("handle_clarification", END)
    graph.add_edge("handle_approval", END)

    return graph


def compile_agent_graph(nodes: AgentNodes):
    """Build and compile the graph, returning a runnable."""
    graph = build_agent_graph(nodes)
    return graph.compile()


# ── Routing functions ──────────────────────────────────────────────────


def _route_after_schema(state: AgentState) -> str:
    if state.get("error"):
        return "error"
    return "continue"


def _route_after_intent(state: AgentState) -> str:
    if state.get("error"):
        return "error"
    if state.get("intent") == "clarification":
        return "clarification"
    return "generate"


def _route_after_generation(state: AgentState) -> str:
    if state.get("error") or not state.get("generated_sql"):
        return "error"
    return "validate"


def _route_after_validation(state: AgentState) -> str:
    if not state.get("validation_valid", False):
        errors = state.get("validation_errors", [])
        logger.warning("SQL validation failed: %s", errors)
        return "error"
    # `route` is produced before the model is called.  It is a deterministic
    # policy decision, so the model cannot lower the safety bar by changing
    # its intent label.  SQLGlot may add additional confirmation requirements.
    if state.get("route") == "approval" or state.get("requires_confirmation"):
        return "approval"
    return "execute"

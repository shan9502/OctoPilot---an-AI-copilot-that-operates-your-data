"""LangGraph agent graph definition.

Wires the agent nodes into a directed graph with conditional edges:

  get_schema → understand_intent → generate_sql → validate_sql → execute_sql → respond
                     ↓ (clarification)                  ↓ (invalid)
               clarification_handler              correction_loop / error
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from app.agent.nodes import AgentNodes
from app.agent.observer import observer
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
    graph.add_node("read_and_validate", nodes.read_and_validate)
    graph.add_node("handle_validation_findings", nodes.handle_validation_findings)
    graph.add_node("execute_sql", nodes.execute_sql)
    graph.add_node("process_analytics", nodes.process_analytics)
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
        {
            "repair": "generate_sql",
            "read_and_validate": "read_and_validate",
            "execute": "execute_sql",
            "approval": "handle_approval",
            "error": "handle_error",
        },
    )

    graph.add_conditional_edges(
        "read_and_validate",
        _route_after_read_and_validate,
        {
            "findings": "handle_validation_findings",
            "approval": "handle_approval",
            "execute": "execute_sql",
        },
    )

    graph.add_conditional_edges(
        "execute_sql",
        _route_after_execution,
        {
            "analytics": "process_analytics",
            "respond": "respond",
            "error": "handle_error",
        },
    )
    graph.add_edge("process_analytics", "respond")
    graph.add_edge("respond", END)
    graph.add_edge("handle_error", END)
    graph.add_edge("handle_clarification", END)
    graph.add_edge("handle_validation_findings", END)
    graph.add_edge("handle_approval", END)

    return graph


def compile_agent_graph(nodes: AgentNodes):
    """Build and compile the graph, returning a runnable."""
    graph = build_agent_graph(nodes)
    return graph.compile()


# ── Routing functions ──────────────────────────────────────────────────


def _route_after_schema(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if state.get("error"):
        observer.log_transition(from_node="get_schema", to_node="handle_error", reason="schema_error", trace_id=trace_id)
        return "error"
    observer.log_transition(from_node="get_schema", to_node="understand_intent", trace_id=trace_id)
    return "continue"


def _route_after_intent(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if state.get("error"):
        observer.log_transition(from_node="understand_intent", to_node="handle_error", reason="intent_error", trace_id=trace_id)
        return "error"
    if state.get("intent") == "clarification":
        observer.log_transition(from_node="understand_intent", to_node="handle_clarification", reason="ambiguity_detected", trace_id=trace_id)
        return "clarification"
    observer.log_transition(from_node="understand_intent", to_node="generate_sql", reason=state.get("intent"), trace_id=trace_id)
    return "generate"


def _route_after_generation(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if state.get("error") or not state.get("generated_sql"):
        observer.log_transition(from_node="generate_sql", to_node="handle_error", reason="generation_error", trace_id=trace_id)
        return "error"
    observer.log_transition(from_node="generate_sql", to_node="validate_sql", trace_id=trace_id)
    return "validate"


def _route_after_validation(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if not state.get("validation_valid", False):
        errors = state.get("validation_errors", [])
        current_attempt = state.get("repair_attempt", 0)
        max_attempts = state.get("max_repair_attempts", 2)

        if current_attempt < max_attempts:
            next_attempt = current_attempt + 1
            logger.warning(
                "SQL validation failed (repair_attempt=%d/%d). Routing back to generate_sql for repair: %s",
                next_attempt,
                max_attempts,
                errors,
            )
            observer.log_transition(
                from_node="validate_sql",
                to_node="generate_sql",
                reason=f"repair_attempt_{next_attempt}",
                trace_id=trace_id,
            )
            observer.log_repair(
                attempt=next_attempt,
                max_attempts=max_attempts,
                errors=errors,
                trace_id=trace_id,
            )
            return "repair"

        logger.warning(
            "SQL validation failed and max repair attempts reached (%d/%d): %s",
            current_attempt,
            max_attempts,
            errors,
        )
        observer.log_transition(
            from_node="validate_sql",
            to_node="handle_error",
            reason="max_repairs_exceeded",
            trace_id=trace_id,
        )
        return "error"

    intent = (state.get("intent") or "").lower()
    sql = (state.get("generated_sql") or "").strip().upper()
    op = (state.get("operation") or "").upper()
    is_modifying = (
        intent in {"update", "delete"}
        or sql.startswith(("UPDATE", "DELETE"))
        or op in {"UPDATE", "DELETE", "CTE"}
    )
    if is_modifying:
        observer.log_transition(from_node="validate_sql", to_node="read_and_validate", reason="modifying_operation", trace_id=trace_id)
        return "read_and_validate"

    if state.get("route") == "approval" or state.get("requires_confirmation"):
        observer.log_transition(from_node="validate_sql", to_node="handle_approval", reason="policy_approval_required", trace_id=trace_id)
        return "approval"

    observer.log_transition(from_node="validate_sql", to_node="execute_sql", reason="safe_query", trace_id=trace_id)
    return "execute"


def _route_after_read_and_validate(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if state.get("has_validation_blockers"):
        observer.log_transition(from_node="read_and_validate", to_node="handle_validation_findings", reason="blocker_detected", trace_id=trace_id)
        return "findings"
    op = (state.get("operation") or "").upper()
    if (
        state.get("route") == "approval"
        or state.get("requires_confirmation")
        or state.get("intent") in {"update", "delete"}
        or op in {"UPDATE", "DELETE", "CTE"}
    ):
        observer.log_transition(from_node="read_and_validate", to_node="handle_approval", reason="single_confirmation_gate", trace_id=trace_id)
        return "approval"

    observer.log_transition(from_node="read_and_validate", to_node="execute_sql", trace_id=trace_id)
    return "execute"


def _route_after_execution(state: AgentState) -> str:
    trace_id = state.get("trace_id")
    if state.get("error"):
        observer.log_transition(from_node="execute_sql", to_node="handle_error", reason="execution_error", trace_id=trace_id)
        return "error"

    intent = (state.get("intent") or "").lower()
    selected_skills = state.get("selected_skills", [])
    selected_tools = state.get("selected_tools", [])
    goal = (state.get("user_request") or "").lower()

    has_analytics_skills = any(
        "analysis" in s or "forecast" in s or "dashboard" in s or "visualization" in s
        for s in selected_skills
    )
    has_analytics_tools = any(
        t in selected_tools
        for t in (
            "statistical_analysis",
            "time_series_analysis",
            "anomaly_detection",
            "correlation_analysis",
            "forecasting_prediction",
        )
    )
    has_analytics_intent = intent == "analysis" or any(
        w in goal
        for w in (
            "trend",
            "forecast",
            "predict",
            "distribution",
            "correlation",
            "histogram",
            "growth",
            "breakdown",
            "compensation",
            "analysis",
            "analyze",
            "compare",
            "how many",
        )
    )

    if has_analytics_intent or has_analytics_skills or has_analytics_tools:
        observer.log_transition(from_node="execute_sql", to_node="process_analytics", reason="analytics_enrichment", trace_id=trace_id)
        return "analytics"

    observer.log_transition(from_node="execute_sql", to_node="respond", reason="direct_response", trace_id=trace_id)
    return "respond"

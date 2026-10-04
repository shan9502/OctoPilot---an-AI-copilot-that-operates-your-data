"""Agent state — the typed-dict that flows through every LangGraph node."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """State carried between LangGraph nodes.

    All keys are optional (total=False) because different nodes populate
    different keys at different stages.
    """

    # ── Inputs ──
    trace_id: str
    connection_id: str
    user_request: str
    goal: str
    conversation_summary: str
    conversation_context: str
    recent_messages: list[dict[str, Any]]
    constraints: dict[str, Any]

    # ── Intent ──
    intent: str  # read | create | update | delete | analysis | diagnostic | cleanup
    intent_details: dict[str, Any]
    resolved_entity: str
    complexity: str  # simple | medium | complex
    risk: str  # safe | moderate | high | critical
    route: str  # direct | planned | autonomous | approval

    # ── Schema ──
    schema_context: str  # formatted schema text for the LLM
    context: dict[str, Any]
    available_capabilities: list[str]
    selected_skills: list[str]
    selected_tools: list[str]
    memory: list[dict[str, Any]]

    # ── Planning / observations ──
    plan: list[dict[str, Any]]
    current_step: int
    actions: list[dict[str, Any]]
    observations: list[dict[str, Any]]
    approval: dict[str, Any]

    # ── SQL Generation ──
    generated_sql: str
    sql_explanation: str
    tables_used: list[str]

    # ── Validation & Pre-Write Safety ──
    operation: str
    validation_valid: bool
    validation_errors: list[str]
    validation_warnings: list[str]
    requires_confirmation: bool
    confirmation_reason: str
    safety_report: dict[str, Any]
    has_validation_blockers: bool

    # ── Execution ──
    execution_result: dict[str, Any]
    raw_execution_result: dict[str, Any]
    normalized_result: dict[str, Any]
    execution_id: str

    # ── Verification ──
    verification_result: dict[str, Any]

    # ── Response ──
    final_response: str
    final_answer: str
    response_generation_error: str

    # ── Analytics ──
    analytics_result: dict[str, Any]
    data_profile: dict[str, Any]

    # ── Control ──
    error: str
    tool_error: str
    llm_error: str
    retry_count: int
    repair_attempt: int
    max_repair_attempts: int
    replan_count: int
    tool_calls: int


"""Tests for deterministic agent assessment, routing, registries, and policy."""

from __future__ import annotations

from app.agent.graph import _route_after_validation
from app.agent.nodes import AgentNodes
from app.agent.runtime import (
    AutonomousRuntime,
    Complexity,
    ModelRegistry,
    Route,
    default_skill_registry,
    default_tool_registry,
)


class _Knowledge:
    def get_database_profile(self, connection_id):
        return {"database_type": "postgresql"}

    def get_relevant_schema(self, connection_id, goal):
        return "TABLE: customers"

    def get_database_capabilities(self, connection_id):
        return ["select", "update"]


def _runtime() -> AutonomousRuntime:
    return AutonomousRuntime(
        knowledge=_Knowledge(),  # type: ignore[arg-type]
        models=ModelRegistry("test-model"),
        skills=default_skill_registry(),
        tools=default_tool_registry(),
    )


def test_delete_is_routed_to_approval():
    assessment = _runtime().assess("Delete inactive customers")
    assert assessment.intent == "delete"
    assert assessment.route is Route.APPROVAL


def test_simple_read_uses_direct_route():
    assessment = _runtime().assess("Show customers")
    assert assessment.complexity is Complexity.SIMPLE
    assert assessment.route is Route.DIRECT


def test_context_selects_local_capabilities_without_discovery():
    context = _runtime().build_context("conn-1", "show customer records")
    assert context["schema_context"] == "TABLE: customers"
    assert "read_records" in context["skills"]
    assert "query_database" in context["tools"]


def test_policy_route_prevents_execution_after_valid_sql():
    assert _route_after_validation({"validation_valid": True, "route": "approval"}) == "approval"
    assert _route_after_validation({"validation_valid": True, "requires_confirmation": True}) == "approval"


def test_internal_identifier_is_not_a_user_ambiguity():
    assert AgentNodes._is_internal_ambiguity("A four-character ID is required")
    assert AgentNodes._is_internal_ambiguity("dept_no is required")
    assert AgentNodes._is_internal_ambiguity("A unique identifier or code is needed")
    assert AgentNodes._is_internal_ambiguity("Please provide a 4-character ID (for example, `d009`)")
    assert AgentNodes._is_internal_ambiguity("Primary key cannot be null")
    assert not AgentNodes._is_internal_ambiguity("Which department should be removed?")
    assert not AgentNodes._is_internal_ambiguity("Should we delete all matching records or only the first?")

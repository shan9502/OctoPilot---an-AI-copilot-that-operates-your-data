"""Deterministic foundations for a controlled autonomous runtime.

The LLM may suggest a route, plan, skills, or tools, but this module owns the
initial classification, hard limits, and safety gate.  It remains useful even
when an LLM is unavailable.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.knowledge.service import DatabaseKnowledgeService


class Complexity(StrEnum):
    SIMPLE = "simple"
    MEDIUM = "medium"
    COMPLEX = "complex"


class Risk(StrEnum):
    SAFE = "safe"
    MODERATE = "moderate"
    HIGH = "high"
    CRITICAL = "critical"


class Route(StrEnum):
    DIRECT = "direct"
    PLANNED = "planned"
    AUTONOMOUS = "autonomous"
    APPROVAL = "approval"


@dataclass(frozen=True)
class SkillDefinition:
    name: str
    description: str
    when_to_use: str
    required_tools: tuple[str, ...]
    risk: Risk = Risk.SAFE
    permissions: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    handler: Callable[..., Any] | None = None
    risk: Risk = Risk.SAFE


@dataclass(frozen=True)
class ModelConfig:
    role: str
    model: str
    max_tokens: int = 4096
    timeout_seconds: int = 30


@dataclass(frozen=True)
class RuntimeAssessment:
    intent: str
    complexity: Complexity
    risk: Risk
    route: Route


@dataclass(frozen=True)
class RuntimeLimits:
    max_iterations: int = 8
    max_tool_calls: int = 12
    max_replans: int = 2
    max_repair_attempts: int = 2


class ModelRegistry:
    """Role-based model configuration; roles may share one configured model."""

    def __init__(self, default_model: str) -> None:
        self._models: dict[str, ModelConfig] = {}
        for role in (
            "FAST_MODEL", "REASONING_MODEL", "PLANNING_MODEL", "TOOL_SELECTION_MODEL",
            "VERIFICATION_MODEL", "MEMORY_MODEL", "RESPONSE_MODEL",
        ):
            self.register(ModelConfig(role=role, model=default_model))

    def register(self, config: ModelConfig) -> None:
        self._models[config.role] = config

    def get(self, role: str) -> ModelConfig:
        return self._models[role]


class _RetrievalRegistry:
    """Small local keyword retriever.  Embedding indexes can replace it later."""

    def __init__(self) -> None:
        self._items: dict[str, Any] = {}

    def register(self, item: Any) -> None:
        self._items[item.name] = item

    def get(self, name: str) -> Any:
        return self._items[name]

    def retrieve(self, goal: str, *, limit: int = 5) -> list[Any]:
        terms = {term.lower() for term in goal.replace("_", " ").split() if len(term) > 1}
        scored = []
        for item in self._items.values():
            text = f"{item.name} {item.description} {getattr(item, 'when_to_use', '')}".lower().replace("_", " ")
            score = sum(term in text for term in terms)
            if score:
                scored.append((score, item.name, item))
        return [item for _, _, item in sorted(scored, key=lambda row: (-row[0], row[1]))[:limit]]


class SkillRegistry(_RetrievalRegistry):
    pass


class ToolRegistry(_RetrievalRegistry):
    pass


class PolicyEngine:
    """Deterministic authorization.  A model recommendation can never bypass it."""

    def assess(self, intent: str, *, estimated_rows: int | None = None) -> tuple[Risk, bool, str]:
        intent = intent.lower()
        if intent in {"schema_change", "ddl"}:
            return Risk.CRITICAL, False, "Schema changes are blocked by policy."
        if intent == "delete":
            return Risk.HIGH, True, "Deleting data requires explicit approval."
        if intent in {"update", "cleanup"}:
            if estimated_rows is None or estimated_rows > 1:
                return Risk.HIGH, True, "A multi-row change requires explicit approval."
            return Risk.MODERATE, False, "Single-row update allowed by policy."
        if intent == "create":
            return Risk.MODERATE, False, "Create operation allowed by policy."
        return Risk.SAFE, False, "Read-only operation allowed by policy."


class AgentRouter:
    """Maps a deterministic assessment to a bounded runtime route."""

    def route(self, *, complexity: Complexity, risk: Risk, approval_required: bool) -> Route:
        if approval_required or risk is Risk.CRITICAL:
            return Route.APPROVAL
        if complexity is Complexity.SIMPLE:
            return Route.DIRECT
        if complexity is Complexity.MEDIUM:
            return Route.PLANNED
        return Route.AUTONOMOUS


class AutonomousRuntime:
    """Provides assessment and context without rediscovering the target DB."""

    def __init__(
        self,
        *, knowledge: DatabaseKnowledgeService, models: ModelRegistry,
        skills: SkillRegistry, tools: ToolRegistry, policy: PolicyEngine | None = None,
        limits: RuntimeLimits | None = None,
    ) -> None:
        self.knowledge = knowledge
        self.models = models
        self.skills = skills
        self.tools = tools
        self.policy = policy or PolicyEngine()
        self.limits = limits or RuntimeLimits()
        self.router = AgentRouter()

    def assess(self, goal: str) -> RuntimeAssessment:
        intent = self._infer_intent(goal)
        complexity = self._infer_complexity(goal)
        risk, approval_required, _ = self.policy.assess(intent)
        return RuntimeAssessment(intent, complexity, risk, self.router.route(
            complexity=complexity, risk=risk, approval_required=approval_required,
        ))

    def build_context(self, connection_id: str, goal: str) -> dict[str, Any]:
        business_ctx = (
            self.knowledge.get_business_context(connection_id)
            if hasattr(self.knowledge, "get_business_context")
            else {}
        )
        return {
            "database_profile": self.knowledge.get_database_profile(connection_id),
            "business_context": business_ctx,
            "schema_context": self.knowledge.get_relevant_schema(connection_id, goal),
            "skills": [item.name for item in self.skills.retrieve(goal)],
            "tools": [item.name for item in self.tools.retrieve(goal)],
            "capabilities": self.knowledge.get_database_capabilities(connection_id),
        }

    @staticmethod
    def _infer_intent(goal: str) -> str:
        text = goal.lower()
        mapping = {
            "delete": ("delete", "remove", "erase"),
            "update": ("update", "change", "rename", "set "),
            "create": ("create", "add", "insert", "new "),
            "cleanup": ("deduplicate", "duplicate", "clean up", "cleanup"),
            "diagnostic": ("diagnose", "why", "broken", "error"),
            "analysis": ("analyse", "analyze", "trend", "compare", "aggregate"),
        }
        for intent, words in mapping.items():
            if any(word in text for word in words):
                return intent
        return "read"

    @staticmethod
    def _infer_complexity(goal: str) -> Complexity:
        text = goal.lower()
        if any(word in text for word in (" then ", " and ", "duplicate", "safely", "across", "each ")):
            return Complexity.COMPLEX
        if any(word in text for word in ("join", "group", "compare", "aggregate", "order")):
            return Complexity.MEDIUM
        return Complexity.SIMPLE


def default_skill_registry() -> SkillRegistry:
    registry = SkillRegistry()
    for skill in (
        SkillDefinition("read_records", "Read matching database records", "Use for requests to show or list records", ("query_database",)),
        SkillDefinition("create_record", "Create one database record", "Use for explicit create requests", ("insert_record",), Risk.MODERATE),
        SkillDefinition("update_records", "Update existing records", "Use for bounded updates", ("update_record",), Risk.HIGH),
        SkillDefinition("delete_records", "Delete records after approval", "Use for explicit deletion", ("delete_record",), Risk.HIGH),
        SkillDefinition("schema_analysis", "Inspect stored schema intelligence", "Use before unfamiliar database actions", ("get_schema",)),
        SkillDefinition("data_cleanup", "Safely identify cleanup candidates", "Use for duplicate or cleanup tasks", ("query_database", "delete_record"), Risk.HIGH),
    ):
        registry.register(skill)
    return registry


def default_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (
        ToolDefinition("get_schema", "Retrieve stored database schema context"),
        ToolDefinition("inspect_table", "Inspect one table from database knowledge"),
        ToolDefinition("query_database", "Execute validated read SQL to show or list matching records"),
        ToolDefinition("insert_record", "Execute validated insert SQL", risk=Risk.MODERATE),
        ToolDefinition("update_record", "Execute validated update SQL", risk=Risk.HIGH),
        ToolDefinition("delete_record", "Execute approved delete SQL", risk=Risk.HIGH),
        ToolDefinition("validate_sql", "Parse and validate SQL using SQLGlot"),
    ):
        registry.register(tool)
    return registry

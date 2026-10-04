"""Deterministic foundations for a controlled autonomous runtime.

The LLM may suggest a route, plan, skills, or tools, but this module owns the
initial classification, hard limits, and safety gate.  It remains useful even
when an LLM is unavailable.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
import re
from typing import Any

from app.agent.prompts import INTENT_PROMPT, SYSTEM_PROMPT
from app.knowledge.service import DatabaseKnowledgeService
from app.logging import get_logger

logger = get_logger(__name__)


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
class IntentResolution:
    intent: str
    explanation: str = ""
    target_entities: list[str] = field(default_factory=list)
    selected_tools: list[str] = field(default_factory=list)
    resolved_entity: str = ""
    ambiguities: list[str] = field(default_factory=list)


def is_internal_ambiguity(ambiguity: Any) -> bool:
    """Whether an apparent ambiguity is an internal database detail we manage."""
    text = str(ambiguity).lower()
    if re.search(
        r"\b(id|ids|identifier|key|keys|pk|fk|code|codes|no|num|number|sequence|column|columns|field|fields|schema|table|tables|sql|database|format|char|character|varchar|type|prefix|suffix|dept_no|emp_no|dept_name)\b",
        text,
    ):
        return True
    words = set(re.findall(r"[a-z0-9_]+", text))
    internal_terms = {
        "id", "ids", "identifier", "identifiers", "key", "keys", "pk", "fk",
        "code", "codes", "no", "num", "number", "numbers", "sequence", "column",
        "columns", "field", "fields", "schema", "table", "tables", "sql", "database",
        "format", "char", "character", "varchar", "datatype", "type", "prefix",
        "suffix", "auto", "autoincrement", "serial", "unique", "null", "nullable",
        "dept_no", "emp_no", "dept_name",
    }
    return bool(words & internal_terms)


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
    selected_tools: list[str] = field(default_factory=list)
    target_entities: list[str] = field(default_factory=list)
    resolved_entity: str = ""
    ambiguities: list[str] = field(default_factory=list)
    explanation: str = ""


@dataclass(frozen=True)
class RuntimeLimits:
    max_iterations: int = 8
    max_tool_calls: int = 12
    max_replans: int = 2
    max_repair_attempts: int = 2


class ModelRegistry:
    """Role-based model configuration supporting multi-model architectures."""

    def __init__(
        self,
        default_model: str,
        *,
        decision_model: str | None = None,
        smaller_model: str | None = None,
    ) -> None:
        self._models: dict[str, ModelConfig] = {}
        decision = (decision_model or default_model).strip()
        smaller = (smaller_model or decision_model or default_model).strip()
        default = default_model.strip()

        role_map = {
            "FAST_MODEL": smaller,
            "MEMORY_MODEL": smaller,
            "SUMMARIZATION_MODEL": smaller,
            "TOOL_SELECTION_MODEL": decision,
            "DECISION_MODEL": decision,
            "INTENT_MODEL": decision,
            "REASONING_MODEL": default,
            "PLANNING_MODEL": default,
            "SQL_MODEL": default,
            "RESPONSE_MODEL": default,
            "VERIFICATION_MODEL": default,
        }
        for role, model_name in role_map.items():
            self.register(ModelConfig(role=role, model=model_name))

    def register(self, config: ModelConfig) -> None:
        self._models[config.role] = config

    def get(self, role: str) -> ModelConfig:
        if role in self._models:
            return self._models[role]
        fallback_model = self._models.get("REASONING_MODEL", ModelConfig(role="REASONING_MODEL", model="default")).model
        return ModelConfig(role=role, model=fallback_model)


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
        decision_llm: Any | None = None,
    ) -> None:
        self.knowledge = knowledge
        self.models = models
        self.skills = skills
        self.tools = tools
        self.policy = policy or PolicyEngine()
        self.limits = limits or RuntimeLimits()
        self.router = AgentRouter()
        self.decision_llm = decision_llm

    @staticmethod
    def _infer_intent(goal: str, conversation_context: str = "") -> str:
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

        # Check for continuation / anaphoric attribute assignment when conversation context exists
        if conversation_context:
            continuation_cues = (
                "his ", "her ", "their ", "its ", "title is", "salary is", "salary to",
                "department is", "dept is", "role is", "position is", "status is",
                "name is", "email is", "first name", "last name", "hire date", "birth date",
            )
            if any(cue in text for cue in continuation_cues):
                ctx_lower = conversation_context.lower()
                # If the context indicates a creation is currently in progress, treat as create continuation
                if any(w in ctx_lower for w in ("create", "insert", "add new", "adding")) and not any(w in ctx_lower for w in ("completed", "already added", "done", "created")):
                    return "create"
                # Otherwise, updating / enriching the established entity
                return "update"

        return "read"

    @staticmethod
    def _infer_complexity(goal: str) -> Complexity:
        text = goal.lower()
        if any(word in text for word in (" then ", " and ", "duplicate", "safely", "across", "each ")):
            return Complexity.COMPLEX
        if any(word in text for word in ("join", "group", "compare", "aggregate", "order")):
            return Complexity.MEDIUM
        return Complexity.SIMPLE

    def resolve_intent(
        self,
        goal: str,
        *,
        schema_context: str = "",
        conversation_context: str = "",
    ) -> IntentResolution:
        """Authoritative intent, entity, and tool resolution using DECISION_MODEL with deterministic fallback."""
        return resolve_intent_with_model(
            decision_llm=self.decision_llm,
            goal=goal,
            schema_context=schema_context,
            conversation_context=conversation_context,
            tools_registry=self.tools,
        )

    def assess(
        self,
        goal: str,
        conversation_context: str = "",
        schema_context: str = "",
    ) -> RuntimeAssessment:
        resolution = self.resolve_intent(
            goal,
            schema_context=schema_context,
            conversation_context=conversation_context,
        )
        complexity = self._infer_complexity(goal)
        risk, approval_required, _ = self.policy.assess(resolution.intent)
        route = self.router.route(
            complexity=complexity, risk=risk, approval_required=approval_required,
        )
        return RuntimeAssessment(
            intent=resolution.intent,
            complexity=complexity,
            risk=risk,
            route=route,
            selected_tools=resolution.selected_tools,
            target_entities=resolution.target_entities,
            resolved_entity=resolution.resolved_entity,
            ambiguities=resolution.ambiguities,
            explanation=resolution.explanation,
        )

    def select_tools(
        self,
        goal: str,
        conversation_context: str = "",
        schema_context: str = "",
    ) -> list[str]:
        """Select appropriate tools for the user goal using DECISION_MODEL if available, falling back to retrieval."""
        resolution = self.resolve_intent(
            goal,
            schema_context=schema_context,
            conversation_context=conversation_context,
        )
        return resolution.selected_tools

    def build_context(
        self,
        connection_id: str,
        goal: str,
        conversation_context: str = "",
        pre_resolved_tools: list[str] | None = None,
    ) -> dict[str, Any]:
        business_ctx = (
            self.knowledge.get_business_context(connection_id)
            if hasattr(self.knowledge, "get_business_context")
            else {}
        )
        combined_goal = f"{goal} {conversation_context}" if conversation_context else goal
        tools = (
            pre_resolved_tools
            if pre_resolved_tools is not None
            else self.select_tools(goal, conversation_context=conversation_context)
        )
        return {
            "database_profile": self.knowledge.get_database_profile(connection_id),
            "business_context": business_ctx,
            "schema_context": self.knowledge.get_relevant_schema(connection_id, combined_goal),
            "skills": [item.name for item in self.skills.retrieve(combined_goal)],
            "tools": tools,
            "capabilities": self.knowledge.get_database_capabilities(connection_id),
        }


def resolve_intent_with_model(
    *,
    decision_llm: Any | None,
    goal: str,
    schema_context: str = "",
    conversation_context: str = "",
    tools_registry: ToolRegistry | None = None,
    available_tools: Sequence[str] | None = None,
) -> IntentResolution:
    """Authoritative intent, entity, and tool resolution using DECISION_MODEL with deterministic fallback."""
    if decision_llm:
        try:
            from pydantic import BaseModel, Field

            class IntentModelResponse(BaseModel):
                intent: str
                explanation: str = ""
                target_entities: list[str] = Field(default_factory=list)
                selected_tools: list[str] = Field(default_factory=list)
                resolved_entity: str = ""
                ambiguities: list[str] = Field(default_factory=list)

            prompt = INTENT_PROMPT.format(
                schema_context=schema_context or "",
                user_request=goal,
                conversation_summary=conversation_context or "No previous conversation.",
            )
            response = decision_llm.generate_structured(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_model=IntentModelResponse,
            )
            from app.llm.tracker import record_response_tokens
            record_response_tokens(response)
            data = response.structured or {}
            raw_intent = data.get("intent", "read")
            ambiguities = [
                a for a in data.get("ambiguities", []) if not is_internal_ambiguity(a)
            ]

            valid_tool_names = (
                list(available_tools)
                if available_tools is not None
                else (list(tools_registry._items.keys()) if tools_registry else [])
            )
            selected_tools = [
                t for t in data.get("selected_tools", [])
                if isinstance(t, str) and t.strip() and (not valid_tool_names or t in valid_tool_names)
            ]
            if not selected_tools and tools_registry:
                selected_tools = [item.name for item in tools_registry.retrieve(goal)]

            final_intent = "clarification" if ambiguities else raw_intent
            if final_intent == "clarification" and not ambiguities:
                final_intent = AutonomousRuntime._infer_intent(goal, conversation_context=conversation_context)

            return IntentResolution(
                intent=final_intent,
                explanation=data.get("explanation", ""),
                target_entities=data.get("target_entities", []),
                selected_tools=selected_tools,
                resolved_entity=data.get("resolved_entity", ""),
                ambiguities=ambiguities,
            )
        except Exception as e:
            logger.warning("Decision LLM resolution failed, using fallback: %s", e)

    # Deterministic fallback
    inferred = AutonomousRuntime._infer_intent(goal, conversation_context=conversation_context)
    fallback_tools = (
        [item.name for item in tools_registry.retrieve(goal)]
        if tools_registry
        else (["query_database"] if inferred == "read" else ["insert_record", "update_record", "query_database"])
    )
    return IntentResolution(
        intent=inferred,
        explanation="Inferred from pattern matching fallback",
        selected_tools=fallback_tools,
    )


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

"""Agent graph nodes — each function takes AgentState, does one thing, returns updates.

Node chain: understand_intent → get_schema → generate_sql → validate_sql → execute_sql → verify → respond
"""

from __future__ import annotations

import json
from typing import Any

from app.agent.prompts import (
    CLARIFICATION_PROMPT,
    INTENT_PROMPT,
    RESPONSE_PROMPT,
    SQL_GENERATION_PROMPT,
    SYSTEM_PROMPT,
)
from app.agent.state import AgentState
from app.capabilities.database import DatabaseCapability
from app.capabilities.schema import SchemaCapability
from app.connectors.base import DatabaseConnector
from app.execution.validator import SQLValidator, ValidationResult
from app.llm.base import LLMProvider
from app.logging import get_logger
from app.schema.models import DatabaseSchema

logger = get_logger(__name__)


class AgentNodes:
    """Stateful collection of node functions wired to application services.

    Each method is a LangGraph node: takes state, returns partial state update.
    """

    def __init__(
        self,
        *,
        llm: LLMProvider,
        schema_capability: SchemaCapability,
        database_capability: DatabaseCapability,
        connector: DatabaseConnector,
        validator: SQLValidator,
    ) -> None:
        self._llm = llm
        self._schema_cap = schema_capability
        self._db_cap = database_capability
        self._connector = connector
        self._validator = validator

    # ── 1. Schema Context ──────────────────────────────────────────────

    def get_schema_context(self, state: AgentState) -> dict[str, Any]:
        """Load and format the schema for the LLM context."""
        try:
            schema_text = self._schema_cap.get_schema_context(
                state["connection_id"],
                state["user_request"],
            )
            return {"schema_context": schema_text}
        except Exception as e:
            logger.error("Schema retrieval failed: %s", e)
            return {"error": f"Could not load schema: {e}"}

    # ── 2. Understand Intent ───────────────────────────────────────────

    def understand_intent(self, state: AgentState) -> dict[str, Any]:
        """Classify the user's intent using the LLM."""
        from pydantic import BaseModel, Field

        class IntentResponse(BaseModel):
            intent: str
            explanation: str = ""
            target_entities: list[str] = Field(default_factory=list)
            ambiguities: list[str] = Field(default_factory=list)

        prompt = INTENT_PROMPT.format(
            schema_context=state.get("schema_context", ""),
            user_request=state["user_request"],
        )

        try:
            response = self._llm.generate_structured(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_model=IntentResponse,
            )
            data = response.structured or {}
            intent = data.get("intent", "read")
            ambiguities = data.get("ambiguities", [])

            if intent == "clarification" or (ambiguities and len(ambiguities) > 0):
                return {
                    "intent": "clarification",
                    "intent_details": data,
                }

            return {
                "intent": intent,
                "intent_details": data,
            }
        except Exception as e:
            logger.error("Intent classification failed: %s", e)
            return {"intent": "read", "intent_details": {"error": str(e)}}

    # ── 3. Generate SQL ────────────────────────────────────────────────

    def generate_sql(self, state: AgentState) -> dict[str, Any]:
        """Ask the LLM to produce a SQL query."""
        from pydantic import BaseModel, Field

        class SQLResponse(BaseModel):
            sql: str
            explanation: str = ""
            tables_used: list[str] = Field(default_factory=list)

        prompt = SQL_GENERATION_PROMPT.format(
            schema_context=state.get("schema_context", ""),
            user_request=state["user_request"],
            intent=state.get("intent", "read"),
        )

        try:
            response = self._llm.generate_structured(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_model=SQLResponse,
            )
            data = response.structured or {}
            return {
                "generated_sql": data.get("sql", ""),
                "sql_explanation": data.get("explanation", ""),
                "tables_used": data.get("tables_used", []),
            }
        except Exception as e:
            logger.error("SQL generation failed: %s", e)
            return {"error": f"SQL generation failed: {e}"}

    # ── 4. Validate SQL ────────────────────────────────────────────────

    def validate_sql(self, state: AgentState) -> dict[str, Any]:
        """Validate the generated SQL using SQLGlot + schema."""
        sql = state.get("generated_sql", "")
        if not sql:
            return {
                "validation_valid": False,
                "validation_errors": ["No SQL was generated"],
            }

        # Load schema for validation
        try:
            schema = self._schema_cap.get_schema(state["connection_id"])
        except Exception:
            schema = None

        result = self._validator.validate(sql, schema)
        return {
            "validation_valid": result.valid,
            "validation_errors": result.errors,
            "validation_warnings": result.warnings,
            "requires_confirmation": result.requires_confirmation,
            "confirmation_reason": result.confirmation_reason,
            "generated_sql": result.normalized_sql or sql,
        }

    # ── 5. Execute SQL ─────────────────────────────────────────────────

    def execute_sql(self, state: AgentState) -> dict[str, Any]:
        """Execute the validated SQL against the target database."""
        sql = state.get("generated_sql", "")
        if not sql:
            return {"error": "No SQL to execute"}

        result = self._db_cap.execute_query(
            self._connector,
            state["connection_id"],
            sql,
            user_request=state.get("user_request"),
        )
        return {
            "execution_result": result,
            "execution_id": result.get("execution_id", ""),
        }

    # ── 6. Respond ─────────────────────────────────────────────────────

    def generate_response(self, state: AgentState) -> dict[str, Any]:
        """Generate a natural-language response summarising the result."""
        execution = state.get("execution_result", {})
        prompt = RESPONSE_PROMPT.format(
            user_request=state.get("user_request", ""),
            sql=state.get("generated_sql", ""),
            operation=state.get("intent", ""),
            result=json.dumps(execution, default=str)[:3000],  # cap size
        )

        try:
            response = self._llm.generate(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
            )
            return {"final_response": response.content}
        except Exception as e:
            logger.error("Response generation failed: %s", e)
            # Fallback to a basic response
            if execution.get("status") == "success":
                rows = execution.get("row_count", 0)
                affected = execution.get("rows_affected", 0)
                return {
                    "final_response": f"Query executed successfully. {rows} rows returned, {affected} rows affected."
                }
            return {"final_response": f"Query failed: {execution.get('error', 'Unknown error')}"}

    # ── Error / Clarification ──────────────────────────────────────────

    def handle_error(self, state: AgentState) -> dict[str, Any]:
        """Handle errors by generating a user-friendly message."""
        error = state.get("error", "An unexpected error occurred")
        return {"final_response": f"I encountered an issue: {error}"}

    def handle_clarification(self, state: AgentState) -> dict[str, Any]:
        """Generate a clarification question."""
        details = state.get("intent_details", {})
        ambiguities = details.get("ambiguities", [])

        prompt = CLARIFICATION_PROMPT.format(
            user_request=state.get("user_request", ""),
            schema_context=state.get("schema_context", ""),
            ambiguities=json.dumps(ambiguities),
        )

        try:
            response = self._llm.generate(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
            )
            return {"final_response": response.content}
        except Exception as e:
            return {
                "final_response": "I need more information to process your request. Could you please be more specific?"
            }

    def handle_approval(self, state: AgentState) -> dict[str, Any]:
        """Stop before a policy-gated action; approval is never inferred from text."""
        reason = state.get("confirmation_reason") or "This operation requires explicit approval."
        sql = state.get("generated_sql", "")
        return {
            "approval": {"required": True, "reason": reason, "sql": sql},
            "final_response": (
                f"I prepared an operation but did not execute it. {reason} "
                "Review the proposed SQL; explicit approval execution is the next workflow to add."
            ),
        }

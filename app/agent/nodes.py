"""Agent graph nodes — each function takes AgentState, does one thing, returns updates.

Node chain: understand_intent → get_schema → generate_sql → validate_sql → execute_sql → verify → respond
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.agent.observer import observer
from app.agent.prompts import (
    APPROVAL_PROMPT,
    CLARIFICATION_PROMPT,
    INTENT_PROMPT,
    RESPONSE_PROMPT,
    SQL_GENERATION_PROMPT,
    SYSTEM_PROMPT,
    VALIDATION_FINDINGS_PROMPT,
)
from app.agent.runtime import is_internal_ambiguity, resolve_intent_with_model
from app.agent.state import AgentState
from app.capabilities.database import DatabaseCapability
from app.capabilities.safety import ReadAndValidateCapability, SafetyImpactReport
from app.capabilities.schema import SchemaCapability
from app.connectors.base import DatabaseConnector
from app.execution.validator import SQLValidator
from app.llm.base import LLMProvider
from app.llm.tracker import record_response_tokens
from app.logging import get_logger

logger = get_logger(__name__)


def format_verified_result(
    columns: list[str],
    rows: list[dict[str, Any]],
    rows_affected: int = 0,
    intent: str = "",
) -> str:
    """Format verified database results cleanly when LLM response generation fails."""
    if not rows:
        if intent in ("update", "delete", "create"):
            action = "created" if intent == "create" else ("updated" if intent == "update" else "deleted")
            return f"Done — the operation completed successfully ({rows_affected} record(s) {action})."
        return "The query ran successfully, but no matching records were found."

    if len(rows) == 1:
        row = rows[0]
        lines = ["Here is the verified record from the database:"]
        for col in columns:
            val = row.get(col)
            val_str = "null" if val is None else str(val)
            lines.append(f"- **{col}**: {val_str}")
        return "\n".join(lines)

    lines = [f"Retrieved {len(rows)} verified record(s):", ""]
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join(["---"] * len(columns)) + " |"
    lines.append(header)
    lines.append(divider)
    for row in rows[:50]:
        row_vals = ["null" if row.get(c) is None else str(row.get(c)) for c in columns]
        lines.append("| " + " | ".join(row_vals) + " |")
    return "\n".join(lines)


class AgentNodes:
    """Stateful collection of node functions wired to application services.

    Each method is a LangGraph node: takes state, returns partial state update.
    """

    def __init__(
        self,
        *,
        llm: LLMProvider,
        decision_llm: LLMProvider | None = None,
        smaller_llm: LLMProvider | None = None,
        schema_capability: SchemaCapability,
        database_capability: DatabaseCapability,
        connector: DatabaseConnector,
        validator: SQLValidator,
        safety_capability: ReadAndValidateCapability | None = None,
    ) -> None:
        self._llm = llm  # Primary model: SQL generation, response generation, higher reasoning tasks
        self._decision_llm = decision_llm or llm  # Decision model: Intent classification, tool selections
        self._smaller_llm = smaller_llm or decision_llm or llm  # Smaller model: lightweight tasks
        self._schema_cap = schema_capability
        self._db_cap = database_capability
        self._connector = connector
        self._validator = validator
        self._safety_cap = safety_capability or ReadAndValidateCapability()

    # ── 1. Schema Context ──────────────────────────────────────────────

    def get_schema_context(self, state: AgentState) -> dict[str, Any]:
        """Load and format the schema for the LLM context."""
        trace_id = state.get("trace_id")
        observer.log_state(node="get_schema", iteration=state.get("retry_count", 0) + 1, trace_id=trace_id)
        try:
            business_context = state.get("context", {}).get("business_context")
            schema_text = self._schema_cap.get_schema_context(
                state["connection_id"],
                state["user_request"],
                business_context=business_context,
            )
            return {"schema_context": schema_text}
        except Exception as e:
            logger.error("Schema retrieval failed: %s", e)
            observer.log_error(node="get_schema", error_type=type(e).__name__, message=str(e), trace_id=trace_id)
            return {"error": f"Could not load schema: {e}"}

    # ── 2. Understand Intent ───────────────────────────────────────────

    def understand_intent(self, state: AgentState) -> dict[str, Any]:
        """Classify the user's intent and select appropriate tools using the authoritative decision model."""
        trace_id = state.get("trace_id")
        observer.log_state(node="understand_intent", iteration=state.get("retry_count", 0) + 1, trace_id=trace_id)

        intent_details = state.get("intent_details")
        # Check if pre-graph runtime assessment already performed authoritative resolution with the decision model
        if intent_details and intent_details.get("intent"):
            intent = intent_details["intent"]
            business_ambiguities = intent_details.get("ambiguities", [])
            selected_tools = intent_details.get("selected_tools", [])
            resolved_entity = intent_details.get("resolved_entity", "")

            if business_ambiguities:
                observer.log_routing(
                    intent="clarification",
                    complexity=state.get("complexity", "simple"),
                    risk=state.get("risk", "safe"),
                    route="clarification",
                    trace_id=trace_id,
                )
                updates: dict[str, Any] = {
                    "intent": "clarification",
                    "intent_details": intent_details,
                    "route": "clarification",
                }
                if resolved_entity:
                    updates["resolved_entity"] = resolved_entity
                if selected_tools:
                    updates["selected_tools"] = selected_tools
                return updates

            observer.log_routing(
                intent=intent,
                complexity=state.get("complexity", "simple"),
                risk=state.get("risk", "safe"),
                route=state.get("route", "direct"),
                trace_id=trace_id,
            )
            updates = {
                "intent": intent,
                "intent_details": intent_details,
            }
            if resolved_entity:
                updates["resolved_entity"] = resolved_entity
            if selected_tools:
                updates["selected_tools"] = selected_tools
            return updates

        # Otherwise, run the authoritative resolution engine
        conv_context = (
            state.get("conversation_context")
            or state.get("conversation_summary")
            or "No previous conversation."
        )
        try:
            resolution = resolve_intent_with_model(
                decision_llm=self._decision_llm,
                goal=state["user_request"],
                schema_context=state.get("schema_context", ""),
                conversation_context=conv_context,
            )

            details = {
                "intent": resolution.intent,
                "explanation": resolution.explanation,
                "target_entities": resolution.target_entities,
                "selected_tools": resolution.selected_tools,
                "resolved_entity": resolution.resolved_entity,
                "ambiguities": resolution.ambiguities,
            }

            if resolution.ambiguities:
                observer.log_routing(
                    intent="clarification",
                    complexity=state.get("complexity", "simple"),
                    risk=state.get("risk", "safe"),
                    route="clarification",
                    trace_id=trace_id,
                )
                updates = {
                    "intent": "clarification",
                    "intent_details": details,
                    "route": "clarification",
                }
                if resolution.resolved_entity:
                    updates["resolved_entity"] = resolution.resolved_entity
                if resolution.selected_tools:
                    updates["selected_tools"] = resolution.selected_tools
                return updates

            observer.log_routing(
                intent=resolution.intent,
                complexity=state.get("complexity", "simple"),
                risk=state.get("risk", "safe"),
                route=state.get("route", "direct"),
                trace_id=trace_id,
            )
            updates = {
                "intent": resolution.intent,
                "intent_details": details,
            }
            if resolution.resolved_entity:
                updates["resolved_entity"] = resolution.resolved_entity
            if resolution.selected_tools:
                updates["selected_tools"] = resolution.selected_tools
            return updates
        except Exception as e:
            logger.error("Intent classification failed: %s", e)
            observer.log_error(node="understand_intent", error_type=type(e).__name__, message=str(e), trace_id=trace_id)
            return {"intent": "read", "intent_details": {"error": str(e)}}

    # ── 3. Generate SQL ────────────────────────────────────────────────

    def generate_sql(self, state: AgentState) -> dict[str, Any]:
        """Ask the LLM to produce a SQL query."""
        trace_id = state.get("trace_id")
        repair_attempt = state.get("repair_attempt", 0)
        val_errors = state.get("validation_errors", [])
        is_repair = bool(val_errors and not state.get("validation_valid", True))
        if is_repair:
            repair_attempt += 1

        state_attrs: dict[str, Any] = {
            "node": "generate_sql",
            "iteration": state.get("retry_count", 0) + 1,
            "trace_id": trace_id,
        }
        if repair_attempt > 0:
            state_attrs["repair_attempt"] = repair_attempt
        observer.log_state(**state_attrs)

        from pydantic import BaseModel, Field

        class SQLResponse(BaseModel):
            sql: str
            explanation: str = ""
            tables_used: list[str] = Field(default_factory=list)

        conv_context = (
            state.get("conversation_context")
            or state.get("conversation_summary")
            or "No previous conversation."
        )

        repair_context = ""
        if is_repair:
            failed_sql = state.get("generated_sql", "")
            max_attempts = state.get("max_repair_attempts", 2)
            errors_str = "\n".join(f"- {e}" for e in val_errors)
            repair_context = (
                f"\n\n--- PREVIOUS SQL ATTEMPT FAILED VALIDATION (Repair attempt {repair_attempt} of {max_attempts}) ---\n"
                f"Failed SQL:\n```sql\n{failed_sql}\n```\n"
                f"Validation Errors:\n{errors_str}\n\n"
                f"REPAIR INSTRUCTIONS:\n"
                f"Carefully correct the SQL to eliminate all validation errors above. "
                f"Ensure all referenced tables and columns exist in the database schema and adhere to PostgreSQL syntax.\n"
            )

        prompt = SQL_GENERATION_PROMPT.format(
            schema_context=state.get("schema_context", ""),
            user_request=state["user_request"],
            intent=state.get("intent", "read"),
            conversation_summary=conv_context,
            resolved_entity=state.get("resolved_entity", "") or "None",
        ) + repair_context

        try:
            response = self._llm.generate_structured(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                response_model=SQLResponse,
            )
            record_response_tokens(response)
            data = response.structured or {}
            return {
                "generated_sql": data.get("sql", ""),
                "sql_explanation": data.get("explanation", ""),
                "tables_used": data.get("tables_used", []),
                "repair_attempt": repair_attempt,
                "validation_valid": True,
                "validation_errors": [],
            }
        except Exception as e:
            logger.error("SQL generation failed: %s", e)
            observer.log_error(node="generate_sql", error_type=type(e).__name__, message=str(e), trace_id=trace_id)
            return {"error": f"SQL generation failed: {e}", "repair_attempt": repair_attempt}

    # ── 4. Validate SQL ────────────────────────────────────────────────

    def validate_sql(self, state: AgentState) -> dict[str, Any]:
        """Validate the generated SQL using SQLGlot + schema."""
        trace_id = state.get("trace_id")
        repair_attempt = state.get("repair_attempt", 0)
        state_attrs: dict[str, Any] = {
            "node": "validate_sql",
            "iteration": state.get("retry_count", 0) + 1,
            "trace_id": trace_id,
        }
        if repair_attempt > 0:
            state_attrs["repair_attempt"] = repair_attempt
        observer.log_state(**state_attrs)
        sql = state.get("generated_sql", "")
        if not sql:
            observer.log_validation(valid=False, errors=["No SQL was generated"], trace_id=trace_id)
            return {
                "validation_valid": False,
                "validation_errors": ["No SQL was generated"],
                "repair_attempt": repair_attempt,
            }

        # Load schema for validation
        try:
            schema = self._schema_cap.get_schema(state["connection_id"])
        except Exception:
            schema = None

        result = self._validator.validate(sql, schema)
        observer.log_validation(
            valid=result.valid,
            operation=result.operation,
            tables=result.tables_referenced,
            errors=result.errors,
            trace_id=trace_id,
        )
        return {
            "validation_valid": result.valid,
            "validation_errors": result.errors,
            "validation_warnings": result.warnings,
            "requires_confirmation": result.requires_confirmation,
            "confirmation_reason": result.confirmation_reason,
            "generated_sql": result.normalized_sql or sql,
            "repair_attempt": repair_attempt,
            "operation": result.operation,
        }

    # ── 5. Execute SQL ─────────────────────────────────────────────────

    def execute_sql(self, state: AgentState) -> dict[str, Any]:
        """Execute the validated SQL against the target database and verify outcome."""
        trace_id = state.get("trace_id")
        sql = state.get("generated_sql", "")
        if not sql:
            observer.log_error(node="execute_sql", error_type="ValueError", message="No SQL to execute", trace_id=trace_id)
            return {"error": "No SQL to execute"}

        if state.get("has_validation_blockers"):
            observer.log_error(node="execute_sql", error_type="SafetyBlockerError", message="Execution blocked by safety policy", trace_id=trace_id)
            return {"error": "Execution blocked by safety policy", "tool_error": "Execution blocked by safety policy"}

        if not state.get("validation_valid", True):
            observer.log_error(node="execute_sql", error_type="ValidationError", message="Execution blocked: SQL is invalid", trace_id=trace_id)
            return {"error": "Execution blocked: SQL is invalid", "tool_error": "Execution blocked: SQL is invalid"}

        if state.get("requires_confirmation") and not state.get("confirmed", False):
            observer.log_error(node="execute_sql", error_type="ConfirmationRequiredError", message="Execution requires user confirmation", trace_id=trace_id)
            return {"error": "Execution requires user confirmation", "tool_error": "Execution requires user confirmation"}

        observer.log_tool(tool="database_capability", action="execute_query", trace_id=trace_id)
        result = self._db_cap.execute_query(
            self._connector,
            state["connection_id"],
            sql,
            user_request=state.get("user_request"),
        )
        observer.log_database(
            connection_id=state["connection_id"],
            operation=state.get("intent", "query"),
            rows_affected=result.get("rows_affected", 0),
            duration_ms=result.get("duration_ms", 0.0),
            status=result.get("status", "success"),
            error=result.get("error"),
            trace_id=trace_id,
        )

        if result.get("status") == "success":
            observer.log_raw_execution(
                connection_id=state["connection_id"],
                row_count=result.get("row_count", 0),
                columns=result.get("columns", []),
                raw_rows=result.get("raw_rows", []),
                trace_id=trace_id,
            )
            observer.log_normalized_result(
                connection_id=state["connection_id"],
                row_count=result.get("row_count", 0),
                columns=result.get("columns", []),
                rows=result.get("rows", []),
                trace_id=trace_id,
            )

        updates: dict[str, Any] = {
            "execution_result": result,
            "raw_execution_result": {
                "columns": result.get("columns", []),
                "rows": result.get("raw_rows", []),
                "row_count": result.get("row_count", 0),
            },
            "normalized_result": {
                "columns": result.get("columns", []),
                "rows": result.get("rows", []),
                "row_count": result.get("row_count", 0),
            },
            "execution_id": result.get("execution_id", ""),
        }

        if result.get("status") == "error":
            updates["tool_error"] = result.get("error")

        safety_data = state.get("safety_report")
        pre_report = SafetyImpactReport(**safety_data) if safety_data else None

        mutations = self._safety_cap.extract_mutations(sql)
        if pre_report or mutations:
            verification = self._safety_cap.verify_execution(
                self._connector,
                sql,
                pre_report,
                result,
            )
            observer.log_verification(
                operation=verification.get("operation", state.get("intent", "query")),
                expected=verification.get("expected_affected", 0),
                actual=verification.get("actual_affected", 0),
                verified=verification.get("verified", True),
                status=verification.get("status", "success"),
                error=verification.get("diagnosis") if not verification.get("verified") else None,
                trace_id=trace_id,
            )
            updates["verification_result"] = verification

        return updates

    # ── 6. Read Before Write & Dependency Validation ───────────────────

    def read_and_validate(self, state: AgentState) -> dict[str, Any]:
        """Perform mandatory Read Before Write and dependency impact analysis."""
        trace_id = state.get("trace_id")
        sql = state.get("generated_sql", "")
        intent = (state.get("intent") or "").lower()

        sql_upper = sql.strip().upper()
        mutations = self._safety_cap.extract_mutations(sql)
        has_modifying_mutation = any(m.operation in {"UPDATE", "DELETE"} for m in mutations)
        is_modifying = intent in {"update", "delete"} or sql_upper.startswith(("UPDATE", "DELETE")) or has_modifying_mutation
        if not is_modifying:
            return {"has_validation_blockers": False}

        try:
            schema = self._schema_cap.get_schema(state["connection_id"])
        except Exception:
            schema = None

        observer.log_tool(tool="read_and_validate", action="analyze_and_read", trace_id=trace_id)
        report = self._safety_cap.analyze_and_read(
            self._connector,
            state["connection_id"],
            sql,
            schema=schema,
        )
        observer.log_safety(
            operation=report.operation,
            target_table=report.target_table,
            pre_read_count=report.affected_count,
            dependent_count=sum(report.dependent_records.values()),
            risk=report.risk_assessment,
            is_safe=report.is_safe_to_proceed,
            blockers=report.validation_errors,
            trace_id=trace_id,
        )

        updates: dict[str, Any] = {
            "safety_report": report.to_dict(),
            "has_validation_blockers": not report.is_safe_to_proceed,
        }

        if not report.is_safe_to_proceed:
            updates["validation_errors"] = state.get("validation_errors", []) + report.validation_errors
        else:
            impact_desc = "; ".join(report.potential_side_effects) if report.potential_side_effects else (
                f"{report.operation.capitalize()} {report.affected_count} matching record(s)."
            )
            updates["confirmation_reason"] = impact_desc
            updates["requires_confirmation"] = True

        return updates

    # ── 7. Respond ─────────────────────────────────────────────────────

    def generate_response(self, state: AgentState) -> dict[str, Any]:
        """Generate a natural-language response summarising the result."""
        trace_id = state.get("trace_id")
        observer.log_state(node="respond", trace_id=trace_id)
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
            record_response_tokens(response)
            return {"final_response": response.content}
        except Exception as e:
            logger.error("Response generation failed: %s", e)
            observer.log_error(node="respond", error_type=type(e).__name__, message=str(e), trace_id=trace_id)
            observer.log_response_error(error_type=type(e).__name__, message=str(e), fallback_used=True, trace_id=trace_id)
            if execution.get("status") == "success":
                verified_text = format_verified_result(
                    columns=execution.get("columns", []),
                    rows=execution.get("rows", []),
                    rows_affected=execution.get("rows_affected", 0),
                    intent=state.get("intent", ""),
                )
                return {
                    "final_response": verified_text,
                    "llm_error": str(e),
                    "response_generation_error": str(e),
                }
            return {
                "final_response": "I could not complete that request. No changes were made.",
                "llm_error": str(e),
                "response_generation_error": str(e),
            }

    # ── Error / Clarification / Safety Blockers ────────────────────────

    def handle_error(self, state: AgentState) -> dict[str, Any]:
        """Handle errors by generating a user-friendly message."""
        trace_id = state.get("trace_id")
        val_errors = state.get("validation_errors", [])
        if val_errors and not state.get("validation_valid", True):
            error_msg = f"SQL validation failed after {state.get('repair_attempt', 0)} repair attempt(s): {'; '.join(val_errors)}"
        else:
            error_msg = state.get("error", "An error occurred during execution")
        observer.log_error(
            node="handle_error",
            error_type="ExecutionError",
            message=error_msg,
            trace_id=trace_id,
        )
        return {
            "final_response": "I could not complete that request safely. No changes were made.",
            "tool_error": state.get("tool_error") or error_msg,
            "error": error_msg,
        }

    def handle_validation_findings(self, state: AgentState) -> dict[str, Any]:
        """Explain pre-write safety blockers clearly to the user without executing."""
        trace_id = state.get("trace_id")
        report_data = state.get("safety_report", {})
        errors = report_data.get("validation_errors", []) or state.get("validation_errors", ["An issue was found."])
        potential_side_effects = report_data.get("potential_side_effects", [])
        operation = report_data.get("operation") or state.get("intent", "operation")

        observer.log_state(
            node="handle_validation_findings",
            blockers=len(errors),
            trace_id=trace_id,
        )

        prompt = VALIDATION_FINDINGS_PROMPT.format(
            user_request=state.get("user_request", ""),
            operation=operation,
            validation_findings="\n".join(f"- {err}" for err in errors),
            potential_impact="\n".join(f"- {imp}" for imp in potential_side_effects) if potential_side_effects else "Operation would fail or produce unintended side effects.",
        )

        try:
            response = self._llm.generate([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ])
            record_response_tokens(response)
            user_msg = response.content.strip()
            if not user_msg:
                raise ValueError("Empty response")
        except Exception:
            if any("No matching records found" in str(err) for err in errors):
                user_msg = (
                    "I checked the database, but I couldn't find any matching records for your request. "
                    "Because of this, no changes were made."
                )
            else:
                user_msg = (
                    f"I couldn't complete that operation safely because: {'; '.join(errors)}. "
                    "No changes were made to the database. How would you like to proceed?"
                )

        return {"final_response": user_msg}

    def handle_clarification(self, state: AgentState) -> dict[str, Any]:
        """Generate a clarification question."""
        trace_id = state.get("trace_id")
        details = state.get("intent_details", {})
        ambiguities = details.get("ambiguities", [])

        observer.log_state(
            node="handle_clarification",
            ambiguities=len(ambiguities),
            trace_id=trace_id,
        )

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
            record_response_tokens(response)
            return {"final_response": response.content}
        except Exception:
            return {
                "final_response": "I need more information to process your request. Could you please be more specific?"
            }

    def handle_approval(self, state: AgentState) -> dict[str, Any]:
        """Stop before a policy-gated action; prompt user for confirmation with impact summary."""
        trace_id = state.get("trace_id")
        sql = state.get("generated_sql", "")
        user_request = state.get("user_request", "")
        intent = state.get("intent", "action")
        safety_report = state.get("safety_report", {})

        affected_count = safety_report.get("affected_count", 1)
        affected_records = safety_report.get("affected_records", [])

        observer.log_state(
            node="handle_approval",
            required=True,
            affected_count=affected_count,
            trace_id=trace_id,
        )

        # Format concise human summary of affected records
        records_summary_parts = []
        for r in affected_records[:3]:
            name_val = r.get("dept_name") or r.get("name") or r.get("title") or r.get("id") or str(r)
            records_summary_parts.append(str(name_val))
        records_summary = ", ".join(records_summary_parts) if records_summary_parts else "the specified record(s)"

        side_effects = safety_report.get("potential_side_effects", [])
        impact_summary = "; ".join(side_effects) if side_effects else "Permanent modification of database records."

        prompt = APPROVAL_PROMPT.format(
            user_request=user_request,
            operation=intent,
            target_summary=safety_report.get("target_table") or "target table",
            affected_records_summary=records_summary,
            affected_count=f"{affected_count} record(s)",
            impact_summary=impact_summary,
        )
        try:
            response = self._llm.generate([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ])
            record_response_tokens(response)
            human_msg = response.content.strip()
            if not human_msg:
                raise ValueError("Empty approval response")
        except Exception:
            human_msg = (
                f"I'm ready to proceed with your request to {user_request.lower().strip('.!')}. "
                f"This will affect {affected_count} record(s) ({records_summary}). "
                "Please reply with \"yes\" to proceed or \"cancel\" to leave everything as it is."
            )

        return {
            "approval": {
                "required": True,
                "reason": impact_summary,
                "sql": sql,
                "affected_count": affected_count,
                "affected_records": affected_records[:5],
            },
            "final_response": human_msg,
        }

    @staticmethod
    def _is_internal_ambiguity(ambiguity: Any) -> bool:
        """Whether an apparent ambiguity is an implementation detail we own."""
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

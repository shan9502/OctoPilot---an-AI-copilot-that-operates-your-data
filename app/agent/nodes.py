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
from app.agent.runtime import AutonomousRuntime, is_internal_ambiguity, resolve_intent_with_model
from app.agent.state import AgentState
from app.analytics.engine import AnalyticsEngine
from app.analytics.profiler import DataProfiler
from app.analytics.selector import VisualizationSelector
from app.analytics.schemas import (
    AnalyticsMetadata,
    AnalyticsResult,
    AnalyticsStatus,
    AnomalyArtifact,
    ChartArtifact,
    ChartEncoding,
    ChartType,
    DatasetPayload,
    EncodingDataType,
    EncodingField,
    ForecastArtifact,
    InsightEvidence,
    InsightPayload,
    InsightSeverity,
    KPIArtifact,
    KPIDelta,
    TableArtifact,
)
from app.analytics.validator import AnalyticsValidator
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


def _format_friendly_val(val: Any, is_currency: bool = False) -> str:
    """Format numeric values into clean, human-friendly text (e.g. $15.4K, 2.5M, 15,441)."""
    if val is None:
        return "N/A"
    try:
        num = float(val)
    except (ValueError, TypeError):
        return str(val)

    prefix = "$" if is_currency else ""
    abs_num = abs(num)
    if abs_num >= 1_000_000:
        s = f"{num / 1_000_000:.1f}M".replace(".0M", "M")
    elif abs_num >= 1_000:
        s = f"{num / 1_000:.1f}K".replace(".0K", "K")
    elif abs(num - round(num)) < 1e-4:
        s = f"{int(round(num)):,}"
    else:
        s = f"{num:.1f}"

    return f"{prefix}{s}"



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

    # ── 6b. Process Analytics ──────────────────────────────────────────

    def process_analytics(self, state: AgentState) -> dict[str, Any]:
        """Profile data, run analytical algorithms, and generate validated analytics.v1 artifacts."""
        trace_id = state.get("trace_id")
        observer.log_state(node="process_analytics", trace_id=trace_id)

        execution = state.get("execution_result", {})
        rows = execution.get("rows", [])
        columns = execution.get("columns", [])
        goal = state.get("user_request", "")

        # If there are no rows or only a single row / single record, an analytical view
        # is NOT needed. Single record lookups or single row outputs are presented cleanly
        # through the natural language response without distracting analytical containers.
        if not rows or len(rows) <= 1:
            return {
                "analytics_result": None,
                "data_profile": DataProfiler.profile(columns=columns, rows=rows).to_dict() if rows else {},
            }

        profile = DataProfiler.profile(columns=columns, rows=rows)
        skills, tools = AutonomousRuntime.match_analytics_capabilities(goal, profile)

        artifacts: list[Any] = []
        insights: list[InsightPayload] = []

        # 1. Complete / Comprehensive Analysis / Dashboard
        if "dashboard_skill" in skills or any(w in goal.lower() for w in ("complete analysis", "comprehensive analysis", "full breakdown", "dashboard")):
            if profile.has_numeric_measure:
                measure_col = profile.measures[0]
                stats = AnalyticsEngine.compute_descriptive_stats(rows, measure_col)
                is_curr = any(w in measure_col for w in ("salary", "revenue", "cost", "comp", "price", "budget"))
                unit_str = "USD" if is_curr else None
                artifacts.append(KPIArtifact(title=f"Average {measure_col.replace('_', ' ').title()}", value=stats["mean"], unit=unit_str))
                artifacts.append(KPIArtifact(title=f"Median {measure_col.replace('_', ' ').title()}", value=stats["median"], unit=unit_str))
                anomalies = AnalyticsEngine.detect_anomalies(rows, measure_col)
                if anomalies:
                    artifacts.append(
                        AnomalyArtifact(
                            title=f"Unusual {measure_col.replace('_', ' ').title()} Outliers",
                            measure=measure_col,
                            anomaly_count=len(anomalies),
                            anomalous_points=anomalies[:5],
                        )
                    )
                if profile.has_time_dimension:
                    time_col = profile.temporal_dimensions[0]
                    artifacts.append(
                        ChartArtifact(
                            title=f"{measure_col.replace('_', ' ').title()} Trend",
                            chart_type=ChartType.LINE,
                            encoding=ChartEncoding(
                                x=EncodingField(field=time_col, type=EncodingDataType.TEMPORAL),
                                y=EncodingField(field=measure_col, type=EncodingDataType.QUANTITATIVE),
                            ),
                        )
                    )
                elif profile.categorical_dimensions:
                    cat_col = profile.categorical_dimensions[0]
                    artifacts.append(
                        ChartArtifact(
                            title=f"{measure_col.replace('_', ' ').title()} by {cat_col.replace('_', ' ').title()}",
                            chart_type=ChartType.BAR,
                            encoding=ChartEncoding(
                                x=EncodingField(field=cat_col, type=EncodingDataType.NOMINAL),
                                y=EncodingField(field=measure_col, type=EncodingDataType.QUANTITATIVE),
                            ),
                        )
                    )
                avg_fmt = _format_friendly_val(stats['mean'], is_curr)
                med_fmt = _format_friendly_val(stats['median'], is_curr)
                min_fmt = _format_friendly_val(stats['min'], is_curr)
                max_fmt = _format_friendly_val(stats['max'], is_curr)
                evidence = AnalyticsEngine.extract_evidence(measure_col, rows)
                insights.append(
                    InsightPayload(
                        text=f"{measure_col.replace('_', ' ').title()} averages {avg_fmt} (typical: {med_fmt}), spanning from {min_fmt} to {max_fmt} across {stats['count']:,} records.",
                        severity=InsightSeverity.INFO,
                        evidence=evidence,
                    )
                )

        # 2. Forecasting / Prediction
        elif "forecasting_skill" in skills or "forecasting_prediction" in tools:
            if profile.has_time_dimension and profile.has_numeric_measure:
                time_col = profile.temporal_dimensions[0]
                measure_col = profile.measures[0]
                forecast_pts = AnalyticsEngine.forecast_time_series(rows, time_col, measure_col, horizon=2)
                if forecast_pts:
                    artifacts.append(
                        ForecastArtifact(
                            title=f"{measure_col.replace('_', ' ').title()} Forecast",
                            time_dimension=time_col,
                            measure=measure_col,
                            horizon=2,
                            confidence_level=0.95,
                            model_method="holt_linear_trend",
                            series=forecast_pts,
                            is_estimate=True,
                            training_period=[str(rows[0].get(time_col)), str(rows[-1].get(time_col))] if rows else None,
                        )
                    )
                    artifacts.append(
                        ChartArtifact(
                            title=f"Projected {measure_col.replace('_', ' ').title()} Progression",
                            chart_type=ChartType.LINE,
                            is_estimate=True,
                            encoding=ChartEncoding(
                                x=EncodingField(field=time_col, type=EncodingDataType.TEMPORAL, title=time_col.replace('_', ' ').title()),
                                y=EncodingField(field=measure_col, type=EncodingDataType.QUANTITATIVE, title=measure_col.replace('_', ' ').title()),
                            ),
                        )
                    )
                    evidence = AnalyticsEngine.extract_evidence(measure_col, rows, dimension=time_col)
                    pred_step = next((p for p in forecast_pts if p.status == "predicted"), None)
                    is_curr = any(w in measure_col for w in ("salary", "revenue", "cost", "comp", "price", "budget"))
                    proj_val = _format_friendly_val(pred_step.value, is_curr) if pred_step else "projected trend"
                    insights.append(
                        InsightPayload(
                            text=f"Projected {measure_col.replace('_', ' ').title()}: Estimated to reach approximately {proj_val} over the next period (projection based on historical data).",
                            severity=InsightSeverity.INFO,
                            confidence=0.92,
                            evidence=evidence,
                        )
                    )

        # 3. Distribution / Histogram
        elif "statistical_analysis_skill" in skills and any(w in goal.lower() for w in ("distribution", "histogram", "spread", "variance", "percentile")):
            if profile.has_numeric_measure:
                measure_col = profile.measures[0]
                stats = AnalyticsEngine.compute_descriptive_stats(rows, measure_col)
                if stats["count"] > 0:
                    is_curr = any(w in measure_col for w in ("salary", "revenue", "cost", "comp", "price", "budget"))
                    artifacts.append(
                        KPIArtifact(
                            title=f"Median {measure_col.replace('_', ' ').title()}",
                            value=stats["median"],
                            unit="USD" if is_curr else None,
                        )
                    )
                    if stats["bins"]:
                        formatted_bins = []
                        for b in stats["bins"]:
                            bin_dict = dict(b)
                            bin_dict[measure_col] = b.get("count", 0)
                            formatted_bins.append(bin_dict)
                        artifacts.append(
                            ChartArtifact(
                                title=f"{measure_col.replace('_', ' ').title()} Distribution",
                                chart_type=ChartType.HISTOGRAM,
                                encoding=ChartEncoding(
                                    x=EncodingField(field="label", type=EncodingDataType.NOMINAL, title="Range"),
                                    y=EncodingField(field="count", type=EncodingDataType.QUANTITATIVE, aggregate="count", title="Frequency"),
                                ),
                                metadata={"stats": stats, "bins": formatted_bins},
                            )
                        )
                    med_fmt = _format_friendly_val(stats['median'], is_curr)
                    q1_fmt = _format_friendly_val(stats.get('q25', stats.get('q1')), is_curr)
                    q3_fmt = _format_friendly_val(stats.get('q75', stats.get('q3')), is_curr)
                    evidence = AnalyticsEngine.extract_evidence(measure_col, rows)
                    insights.append(
                        InsightPayload(
                            text=f"Typical {measure_col.replace('_', ' ').title()} is {med_fmt}, with the middle 50% of records falling between {q1_fmt} and {q3_fmt}.",
                            severity=InsightSeverity.INFO,
                            evidence=evidence,
                        )
                    )

        # 4. Correlation / Factors
        elif "correlation_analysis" in tools and profile.has_multiple_measures:
            col_x = profile.measures[0]
            col_y = profile.measures[1]
            corr = AnalyticsEngine.compute_correlation(rows, col_x, col_y)
            artifacts.append(
                ChartArtifact(
                    title=f"{col_y.replace('_', ' ').title()} vs {col_x.replace('_', ' ').title()}",
                    chart_type=ChartType.SCATTER,
                    encoding=ChartEncoding(
                        x=EncodingField(field=col_x, type=EncodingDataType.QUANTITATIVE, title=col_x.replace('_', ' ').title()),
                        y=EncodingField(field=col_y, type=EncodingDataType.QUANTITATIVE, title=col_y.replace('_', ' ').title()),
                    ),
                    metadata={"correlation": corr},
                )
            )
            evidence = InsightEvidence(
                metric=col_y,
                dimension=col_x,
                values=[corr.get("coefficient")],
                sample_size=corr.get("sample_size"),
            )
            strength_desc = corr.get("strength", "moderate").replace("_", " ")
            coeff = corr.get("coefficient", 0.0)
            direction = "rises" if coeff > 0 else "decreases"
            x_title = col_x.replace('_', ' ').title()
            y_title = col_y.replace('_', ' ').title()
            insights.append(
                InsightPayload(
                    text=f"{y_title} generally {direction} as {x_title} increases ({strength_desc} correlation).",
                    severity=InsightSeverity.INFO,
                    evidence=evidence,
                )
            )

        # 5. Time Series Trend (Historical)
        elif "time_series_analysis" in tools and profile.has_time_dimension and profile.has_numeric_measure:
            time_col = profile.temporal_dimensions[0]
            measure_col = profile.measures[0]
            trend = AnalyticsEngine.compute_time_series_trend(rows, time_col, measure_col)
            delta_pct = trend.get('delta_percentage', 0.0)
            artifacts.append(
                KPIArtifact(
                    title=f"Net Change ({trend.get('first_period')} - {trend.get('last_period')})",
                    value=f"{delta_pct:+.1f}%",
                    delta=KPIDelta(
                        value=abs(delta_pct),
                        direction=trend.get("trend_direction", "flat"),
                        comparison=f"vs {trend.get('first_period')}",
                    ),
                )
            )
            artifacts.append(
                ChartArtifact(
                    title=f"{measure_col.replace('_', ' ').title()} Over Time",
                    chart_type=ChartType.LINE,
                    encoding=ChartEncoding(
                        x=EncodingField(field=time_col, type=EncodingDataType.TEMPORAL, title=time_col.replace('_', ' ').title()),
                        y=EncodingField(field=measure_col, type=EncodingDataType.QUANTITATIVE, title=measure_col.replace('_', ' ').title()),
                    ),
                )
            )
            evidence = AnalyticsEngine.extract_evidence(measure_col, rows, dimension=time_col)
            verb = "increased" if delta_pct > 0 else ("decreased" if delta_pct < 0 else "remained flat")
            insights.append(
                InsightPayload(
                    text=f"{measure_col.replace('_', ' ').title()} {verb} by {abs(delta_pct):.1f}% between {trend.get('first_period')} and {trend.get('last_period')}.",
                    severity=InsightSeverity.POSITIVE if trend.get("trend_direction") == "up" else (InsightSeverity.WARNING if trend.get("trend_direction") == "down" else InsightSeverity.INFO),
                    evidence=evidence,
                )
            )

        # 6. Generic Intelligent Visualization Selection (Loosely Coupled Contract)
        if not artifacts:
            generic_art = VisualizationSelector.select_visualization(goal, profile, rows)
            if generic_art:
                artifacts.append(generic_art)
                if hasattr(generic_art, "insights") and generic_art.insights:
                    lead_measure = (
                        generic_art.measures[0]
                        if getattr(generic_art, "measures", None)
                        else (profile.measures[0] if profile.measures else profile.columns[0])
                    )
                    insights.append(
                        InsightPayload(
                            text=generic_art.insights[0],
                            severity=InsightSeverity.INFO,
                            evidence=AnalyticsEngine.extract_evidence(lead_measure, rows),
                        )
                    )

        # If no analytical artifacts and no insights were generated, suppress analytical view
        if not artifacts and not insights:
            return {
                "analytics_result": None,
                "data_profile": profile.to_dict(),
                "selected_skills": skills,
                "selected_tools": tools,
            }

        # Assemble canonical result and pass through strict validator
        res_obj = AnalyticsResult(
            schema_version="analytics.v1",
            type="analytics_result",
            status=AnalyticsStatus.SUCCESS,
            dataset=DatasetPayload(
                columns=profile.columns,
                dtypes=profile.dtypes,
                rows=rows,
                row_count=profile.row_count,
            ),
            artifacts=artifacts,
            insights=insights,
            metadata=AnalyticsMetadata(
                skills_invoked=skills,
                tools_used=tools,
                sample_size=profile.row_count,
                execution_time_ms=execution.get("duration_ms", 0.0),
            ),
        )

        validation = AnalyticsValidator.validate_and_sanitize(res_obj)
        sanitized_dict = validation.sanitized_result.to_sanitized_dict()

        return {
            "analytics_result": sanitized_dict,
            "data_profile": profile.to_dict(),
            "selected_skills": skills,
            "selected_tools": tools,
        }

    # ── 7. Respond ─────────────────────────────────────────────────────

    def generate_response(self, state: AgentState) -> dict[str, Any]:
        """Generate a natural-language response summarising the result."""
        trace_id = state.get("trace_id")
        observer.log_state(node="respond", trace_id=trace_id)
        execution = state.get("execution_result", {})
        analytics_result = state.get("analytics_result")

        # Include analytics context if present
        extra_analytics_context = ""
        if analytics_result:
            insights = analytics_result.get("insights", [])
            kpis = [a for a in analytics_result.get("artifacts", []) if a.get("type") == "kpi"]
            forecasts = [a for a in analytics_result.get("artifacts", []) if a.get("type") == "forecast"]
            context_parts = []
            if kpis:
                context_parts.append("Key Metrics: " + ", ".join(f"{k.get('title')}: {k.get('value')}" for k in kpis))
            if insights:
                context_parts.append("Key Insights: " + " ".join(ins.get("text", "") for ins in insights))
            if forecasts:
                context_parts.append("Forecast Note: Projected values are estimates based on historical trends, not recorded actuals. Clearly present future figures as estimates.")
            if context_parts:
                extra_analytics_context = "\nAnalytics Findings:\n" + "\n".join(context_parts)

        prompt = RESPONSE_PROMPT.format(
            user_request=state.get("user_request", ""),
            sql=state.get("generated_sql", ""),
            operation=state.get("intent", ""),
            result=json.dumps(execution, default=str)[:3000] + extra_analytics_context,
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
            if analytics_result and analytics_result.get("insights"):
                # Clean verified analytics fallback message
                insights_summary = "\n".join(f"- {ins.get('text')}" for ins in analytics_result.get("insights", []))
                kpi_summary = "\n".join(f"- **{art.get('title')}**: {art.get('value')}" for art in analytics_result.get("artifacts", []) if art.get("type") == "kpi")
                text_blocks = ["Analysis Complete:"]
                if kpi_summary:
                    text_blocks.append(kpi_summary)
                if insights_summary:
                    text_blocks.append("\n**Findings:**\n" + insights_summary)
                return {
                    "final_response": "\n".join(text_blocks),
                    "llm_error": str(e),
                    "response_generation_error": str(e),
                }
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

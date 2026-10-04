"""Interaction & execution routes — the core agent endpoint."""

from __future__ import annotations

import json
import time
import uuid

from fastapi import APIRouter, HTTPException

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.agent.observer import current_trace_id, observer
from app.api.schemas.api_schemas import (
    ExecutionResponse,
    InteractionRequest,
    InteractionResponse,
    InteractionTechnicalDetails,
    SchemaEnrichRequest,
    TokenUsageDetail,
)
from app.connectors.sql.postgresql import PostgreSQLConnector
from app.exceptions import ConnectionNotFoundError, ExecutionNotFoundError, SchemaNotFoundError
from app.llm.tracker import TokenTracker, active_token_tracker
from app.logging import get_logger
from app.services import Services

logger = get_logger(__name__)

def create_interaction_routes(services: Services) -> APIRouter:
    """Create interaction routes bound to the service container."""
    router = APIRouter(tags=["interactions"])

    @router.post("/interactions", response_model=InteractionResponse)
    def interact(body: InteractionRequest):
        """Continue a database conversation without rediscovering the target DB."""
        trace_id = uuid.uuid4().hex[:8]
        current_trace_id.set(trace_id)
        req_start = time.perf_counter()

        observer.log_request(
            connection_id=body.connection_id,
            conversation_id=body.conversation_id,
            message=body.message,
            trace_id=trace_id,
        )

        tracker = TokenTracker()
        tracker_token = active_token_tracker.set(tracker)

        try:
            decision = services.conversations.confirmation_decision(body.message)
            if not body.conversation_id and decision:
                latest_approval = services.approvals.get_latest_pending_for_connection(body.connection_id)
                if latest_approval:
                    body.conversation_id = latest_approval.conversation_id

            try:
                conversation = services.conversations.begin(body.connection_id, body.conversation_id)
            except ValueError as exc:
                observer.log_error(node="conversations", error_type="ValueError", message=str(exc), trace_id=trace_id)
                observer.log_status(status="failed", error=str(exc), duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                raise HTTPException(status_code=404, detail=str(exc))
            services.conversations.record_user(conversation.id, body.message)

            def _make_response(
                *,
                response_text: str,
                technical_details: InteractionTechnicalDetails,
                analytics_result: dict[str, Any] | None = None,
            ) -> InteractionResponse:
                current_tokens = tracker.get_current_usage()
                try:
                    updated_conv = services.conversation_repo.add_token_usage(
                        conversation.id,
                        input_tokens=current_tokens.input_tokens,
                        output_tokens=current_tokens.output_tokens,
                        total_tokens=current_tokens.total_tokens,
                    )
                    conv_total = TokenUsageDetail(
                        input_tokens=updated_conv.total_input_tokens or 0,
                        output_tokens=updated_conv.total_output_tokens or 0,
                        total_tokens=updated_conv.total_tokens or 0,
                    )
                except Exception as exc:
                    logger.warning("Failed to accumulate conversation token usage: %s", exc)
                    conv_total = current_tokens

                token_usage = tracker.to_interaction_token_usage(conversation_total=conv_total)
                technical_details.token_usage = token_usage
                if analytics_result and not technical_details.analytics_result:
                    technical_details.analytics_result = analytics_result
                return InteractionResponse(
                    connection_id=body.connection_id,
                    conversation_id=conversation.id,
                    user_message=body.message,
                    response=response_text,
                    analytics_result=analytics_result,
                    token_usage=token_usage,
                    technical_details=technical_details,
                )

            pending_approval = services.approvals.get_pending(conversation.id)

            # Ensure connector is active
            connector = services.get_connector(body.connection_id)
            if not connector:
                try:
                    services.connection_repo.get(body.connection_id)
                except ConnectionNotFoundError:
                    observer.log_error(node="connections", error_type="ConnectionNotFoundError", message="Connection not found", trace_id=trace_id)
                    observer.log_status(status="failed", error="Connection not found", duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                    raise HTTPException(status_code=404, detail="Connection not found")

                connector = PostgreSQLConnector()
                connector.connect(services.get_connection_metadata(body.connection_id))
                services.register_connector(body.connection_id, connector)

            # A pending action may be run only by a short, explicit confirmation in
            # the same conversation. If the user provides a different message or query,
            # any pending approval in this conversation is immediately expired to prevent
            # stale or misattributed execution.
            if pending_approval and not decision:
                services.approvals.resolve(pending_approval.id, "expired")
                pending_approval = None

            if pending_approval and decision:
                observer.log_confirmation(
                    approval_id=pending_approval.id,
                    decision=decision,
                    trace_id=trace_id,
                )
                if decision == "cancel":
                    services.approvals.resolve(pending_approval.id, "cancelled")
                    response = "No changes were made. Everything was left as it was."
                    services.conversations.complete_turn(conversation, body.message, response)
                    observer.log_status(status="cancelled", duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                    return _make_response(
                        response_text=response,
                        technical_details=InteractionTechnicalDetails(
                            approval_id=pending_approval.id,
                            approval_status="cancelled",
                        ),
                    )

                schema = services.schema_capability.get_schema(body.connection_id)
                validation = services.validator.validate(pending_approval.proposed_sql, schema)
                observer.log_validation(
                    valid=validation.valid,
                    operation=validation.operation,
                    tables=validation.tables_referenced,
                    errors=validation.errors,
                    trace_id=trace_id,
                )
                if not validation.valid:
                    services.approvals.resolve(pending_approval.id, "failed")
                    response = "I could not complete that change safely, so nothing was changed."
                    services.conversations.complete_turn(conversation, body.message, response)
                    observer.log_status(status="failed", error="validation_failed", duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                    return _make_response(
                        response_text=response,
                        technical_details=InteractionTechnicalDetails(
                            sql=pending_approval.proposed_sql,
                            approval_id=pending_approval.id,
                            approval_status="failed",
                            error="; ".join(validation.errors),
                        ),
                    )

                # Mandatory Pre-Execution Read & Safety Validation
                observer.log_tool(tool="read_and_validate", action="analyze_and_read", trace_id=trace_id)
                safety_report = services.safety_capability.analyze_and_read(
                    connector,
                    body.connection_id,
                    validation.normalized_sql or pending_approval.proposed_sql,
                    schema=schema,
                )
                observer.log_safety(
                    operation=safety_report.operation,
                    target_table=safety_report.target_table,
                    pre_read_count=safety_report.affected_count,
                    dependent_count=sum(safety_report.dependent_records.values()),
                    risk=safety_report.risk_assessment,
                    is_safe=safety_report.is_safe_to_proceed,
                    blockers=safety_report.validation_errors,
                    trace_id=trace_id,
                )
                if not safety_report.is_safe_to_proceed:
                    services.approvals.resolve(pending_approval.id, "failed")
                    response = (
                        f"I stopped before making any changes because: {'; '.join(safety_report.validation_errors)}. "
                        "Nothing was changed in the database."
                    )
                    services.conversations.complete_turn(conversation, body.message, response)
                    observer.log_status(status="blocked_by_safety", error="; ".join(safety_report.validation_errors), duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                    return _make_response(
                        response_text=response,
                        technical_details=InteractionTechnicalDetails(
                            sql=pending_approval.proposed_sql,
                            approval_id=pending_approval.id,
                            approval_status="failed",
                            error="; ".join(safety_report.validation_errors),
                            safety_report=safety_report.to_dict(),
                        ),
                    )

                observer.log_tool(tool="database_capability", action="execute_query", trace_id=trace_id)
                execution = services.database_capability.execute_query(
                    connector,
                    body.connection_id,
                    validation.normalized_sql or pending_approval.proposed_sql,
                    user_request=body.message,
                    confirmed=True,
                )
                observer.log_database(
                    connection_id=body.connection_id,
                    operation=safety_report.operation,
                    target_table=safety_report.target_table,
                    rows_affected=execution.get("rows_affected", 0),
                    duration_ms=execution.get("duration_ms", 0.0),
                    status=execution.get("status", "success"),
                    error=execution.get("error"),
                    trace_id=trace_id,
                )

                # Post-Execution Verification
                verification = services.safety_capability.verify_execution(
                    connector,
                    validation.normalized_sql or pending_approval.proposed_sql,
                    safety_report,
                    execution,
                )
                observer.log_verification(
                    operation=safety_report.operation,
                    expected=safety_report.affected_count,
                    actual=execution.get("rows_affected", 0),
                    verified=verification.get("verified", True),
                    status=verification.get("status", "success"),
                    error=verification.get("diagnosis") if not verification.get("verified") else None,
                    trace_id=trace_id,
                )

                if execution["status"] == "success" and verification.get("verified", True):
                    status = "approved"
                    response = f"Done — I've completed that change for you ({verification.get('actual_affected', 1)} record(s) {safety_report.operation.lower()}d)."
                elif execution["status"] == "success" and not verification.get("verified"):
                    status = "failed"
                    response = f"The operation finished with an unexpected outcome: {verification.get('diagnosis')}. No further actions were taken."
                else:
                    status = "failed"
                    response = "I could not complete that change, so the existing information was left as it was."

                services.approvals.resolve(pending_approval.id, status)
                services.conversations.complete_turn(conversation, body.message, response)
                sql_upper = (pending_approval.proposed_sql or "").strip().upper()
                action_intent = "delete" if sql_upper.startswith("DELETE") else ("update" if sql_upper.startswith("UPDATE") else "create")

                observer.log_status(
                    status=status,
                    rows_affected=verification.get("actual_affected", 0),
                    duration_ms=(time.perf_counter() - req_start) * 1000,
                    trace_id=trace_id,
                )
                return _make_response(
                    response_text=response,
                    technical_details=InteractionTechnicalDetails(
                        execution_id=execution.get("execution_id"),
                        sql=pending_approval.proposed_sql,
                        intent=action_intent,
                        execution_result=execution,
                        approval_id=pending_approval.id,
                        approval_status=status,
                        safety_report=safety_report.to_dict(),
                        verification_report=verification,
                        error=execution.get("error"),
                        tool_error=execution.get("error") if execution.get("status") == "error" else None,
                        raw_execution_result={
                            "columns": execution.get("columns", []),
                            "rows": execution.get("raw_rows", []),
                            "row_count": execution.get("row_count", 0),
                        } if execution.get("raw_rows") is not None else None,
                        normalized_result={
                            "columns": execution.get("columns", []),
                            "rows": execution.get("rows", []),
                            "row_count": execution.get("row_count", 0),
                        } if execution.get("rows") is not None else None,
                    ),
                )

            # A chat request only consumes stored knowledge. Onboarding/sync is
            # explicit so repeated requests never rediscover the target database.
            recent_dialogue = ""
            if hasattr(services.conversations, "format_recent_dialogue"):
                try:
                    recent_dialogue = services.conversations.format_recent_dialogue(
                        conversation.id, exclude_last=True, max_messages=6
                    )
                except Exception:
                    recent_dialogue = ""

            conversation_context = ""
            if hasattr(services.conversations, "build_context_string"):
                conversation_context = services.conversations.build_context_string(
                    summary=conversation.summary, dialogue=recent_dialogue
                )
            else:
                conversation_context = conversation.summary or ""

            recent_history = []
            if hasattr(services.conversations, "get_recent_history"):
                try:
                    recent_history = services.conversations.get_recent_history(
                        conversation.id, exclude_last=True, max_messages=6
                    )
                except Exception:
                    recent_history = []

            schema_context = ""
            if hasattr(services, "knowledge_service") and hasattr(services.knowledge_service, "get_relevant_schema"):
                try:
                    schema_context = services.knowledge_service.get_relevant_schema(body.connection_id, body.message)
                except Exception:
                    schema_context = ""

            try:
                assessment = services.runtime.assess(
                    body.message,
                    conversation_context=conversation_context,
                    schema_context=schema_context,
                )
                runtime_context = services.runtime.build_context(
                    body.connection_id,
                    body.message,
                    conversation_context=conversation_context,
                    pre_resolved_tools=assessment.selected_tools,
                )
            except SchemaNotFoundError:
                observer.log_error(node="router", error_type="SchemaNotFoundError", message="Database is not onboarded", trace_id=trace_id)
                observer.log_status(status="failed", error="Database not onboarded", duration_ms=(time.perf_counter() - req_start) * 1000, trace_id=trace_id)
                raise HTTPException(
                    status_code=409,
                    detail="Database is not onboarded. Run POST /connections/{id}/discover first.",
                )

            observer.log_routing(
                intent=assessment.intent,
                complexity=assessment.complexity.value,
                risk=assessment.risk.value,
                route=assessment.route.value,
                trace_id=trace_id,
            )
            observer.log_skills(
                skills=runtime_context["skills"],
                tools=runtime_context["tools"],
                trace_id=trace_id,
            )

            # Resolve role-based LLMs defensively supporting mock services
            def _resolve_service_llm(role: str) -> Any:
                if isinstance(services, Services):
                    return getattr(services, role, services.llm)
                if hasattr(services, "__dict__") and role in services.__dict__:
                    return getattr(services, role)
                return getattr(services, "llm", None)

            # Build agent nodes wired to this connector
            nodes = AgentNodes(
                llm=services.llm,
                decision_llm=_resolve_service_llm("decision_llm") or services.llm,
                smaller_llm=_resolve_service_llm("smaller_llm") or services.llm,
                schema_capability=services.schema_capability,
                database_capability=services.database_capability,
                safety_capability=services.safety_capability,
                connector=connector,
                validator=services.validator,
            )

            # Compile and run the graph
            graph = compile_agent_graph(nodes)
            resolved_tools = assessment.selected_tools or runtime_context["tools"]
            result = graph.invoke({
                "trace_id": trace_id,
                "connection_id": body.connection_id,
                "user_request": body.message,
                "goal": body.message,
                "conversation_summary": conversation.summary,
                "conversation_context": conversation_context,
                "recent_messages": recent_history,
                "intent": assessment.intent,
                "complexity": assessment.complexity.value,
                "risk": assessment.risk.value,
                "route": assessment.route.value,
                "context": runtime_context,
                "available_capabilities": runtime_context["capabilities"],
                "selected_skills": runtime_context["skills"],
                "selected_tools": resolved_tools,
                "resolved_entity": assessment.resolved_entity,
                "intent_details": {
                    "intent": assessment.intent,
                    "explanation": assessment.explanation,
                    "target_entities": assessment.target_entities,
                    "selected_tools": resolved_tools,
                    "resolved_entity": assessment.resolved_entity,
                    "ambiguities": assessment.ambiguities,
                },
                "retry_count": 0,
                "repair_attempt": 0,
                "max_repair_attempts": getattr(services.runtime.limits, "max_repair_attempts", 2) if hasattr(services, "runtime") and hasattr(services.runtime, "limits") else 2,
            })

            approval_id = None
            approval_status = None
            if result.get("approval", {}).get("required") and result.get("generated_sql"):
                approval = services.approvals.create(
                    connection_id=body.connection_id,
                    conversation_id=conversation.id,
                    proposed_sql=result["generated_sql"],
                    user_facing_description=result.get("final_response", "Requested change"),
                )
                approval_id = approval.id
                approval_status = approval.status

            response = result.get("final_response", "I could not complete that request.")
            analytics_res = result.get("analytics_result")
            services.conversations.complete_turn(
                conversation, body.message, response, analytics_result=analytics_res
            )

            if analytics_res and getattr(services, "analytics_repo", None):
                try:
                    services.analytics_repo.create(
                        connection_id=body.connection_id,
                        conversation_id=conversation.id,
                        execution_id=result.get("execution_id"),
                        user_request=body.message,
                        status=analytics_res.get("status", "success") if isinstance(analytics_res, dict) else "success",
                        schema_version=analytics_res.get("version", "analytics.v1") if isinstance(analytics_res, dict) else "analytics.v1",
                        analytics_json=json.dumps(analytics_res, default=str),
                    )
                except Exception:
                    pass

            if result.get("has_validation_blockers"):
                final_status = "blocked_by_safety"
            elif result.get("approval", {}).get("required"):
                final_status = "approval_required"
            elif result.get("error"):
                final_status = "failed"
            else:
                final_status = "completed"

            observer.log_status(
                status=final_status,
                duration_ms=(time.perf_counter() - req_start) * 1000,
                trace_id=trace_id,
                intent=result.get("intent"),
            )
            return _make_response(
                response_text=response,
                analytics_result=analytics_res,
                technical_details=InteractionTechnicalDetails(
                    execution_id=result.get("execution_id"),
                    sql=result.get("generated_sql"),
                    intent=result.get("intent"),
                    execution_result=result.get("execution_result"),
                    approval_id=approval_id,
                    approval_status=approval_status,
                    safety_report=result.get("safety_report"),
                    verification_report=result.get("verification_result"),
                    error=result.get("error"),
                    tool_error=result.get("tool_error"),
                    llm_error=result.get("llm_error"),
                    response_generation_error=result.get("response_generation_error"),
                    raw_execution_result=result.get("raw_execution_result"),
                    normalized_result=result.get("normalized_result"),
                    analytics_result=analytics_res,
                ),
            )
        finally:
            active_token_tracker.reset(tracker_token)


    @router.get("/executions/{execution_id}", response_model=ExecutionResponse)
    def get_execution(execution_id: str):
        """Get details of a past execution."""
        try:
            ex = services.execution_repo.get(execution_id)
        except ExecutionNotFoundError:
            raise HTTPException(status_code=404, detail="Execution not found")

        return ExecutionResponse(
            id=ex.id,
            connection_id=ex.connection_id,
            user_request=ex.user_request,
            generated_sql=ex.generated_sql,
            status=ex.status,
            rows_affected=ex.rows_affected,
            result_data=json.loads(ex.result_json) if ex.result_json else None,
            duration_ms=ex.duration_ms,
            error=ex.error,
            created_at=ex.created_at,
        )

    @router.patch("/schema/{schema_id}")
    def enrich_schema(schema_id: str, body: SchemaEnrichRequest):
        """Add business descriptions / allowed values to a schema."""
        try:
            if body.entity_name and body.field_name:
                services.schema_capability.update_field_description(
                    schema_id,
                    body.entity_name,
                    body.field_name,
                    description=body.description,
                    allowed_values=body.allowed_values,
                )
            elif body.entity_name:
                services.schema_capability.update_entity_description(
                    schema_id,
                    body.entity_name,
                    body.description,
                )
            else:
                raise HTTPException(status_code=400, detail="entity_name is required")
        except SchemaNotFoundError:
            raise HTTPException(status_code=404, detail="Schema not found")

        return {"status": "updated"}

    return router

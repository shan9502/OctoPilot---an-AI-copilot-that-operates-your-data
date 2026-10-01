"""Interaction & execution routes — the core agent endpoint."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from app.agent.graph import compile_agent_graph
from app.agent.nodes import AgentNodes
from app.api.schemas.api_schemas import (
    ExecutionResponse,
    InteractionRequest,
    InteractionResponse,
    SchemaEnrichRequest,
)
from app.exceptions import ConnectionNotFoundError, ExecutionNotFoundError, SchemaNotFoundError
from app.connectors.sql.postgresql import PostgreSQLConnector
from app.services import Services

router = APIRouter(tags=["interactions"])


def create_interaction_routes(services: Services) -> APIRouter:
    """Create interaction routes bound to the service container."""

    @router.post("/interactions", response_model=InteractionResponse)
    def interact(body: InteractionRequest):
        """Send a natural-language message and get a database response."""
        # Ensure connector is active
        connector = services.get_connector(body.connection_id)
        if not connector:
            try:
                conn_model = services.connection_repo.get(body.connection_id)
            except ConnectionNotFoundError:
                raise HTTPException(status_code=404, detail="Connection not found")

            connector = PostgreSQLConnector()
            connector.connect(services.get_connection_metadata(body.connection_id))
            services.register_connector(body.connection_id, connector)

        # A chat request only consumes stored knowledge.  Onboarding/sync is
        # explicit so repeated requests never rediscover the target database.
        try:
            assessment = services.runtime.assess(body.message)
            runtime_context = services.runtime.build_context(body.connection_id, body.message)
        except SchemaNotFoundError:
            raise HTTPException(
                status_code=409,
                detail="Database is not onboarded. Run POST /connections/{id}/discover first.",
            )

        # Build agent nodes wired to this connector
        nodes = AgentNodes(
            llm=services.llm,
            schema_capability=services.schema_capability,
            database_capability=services.database_capability,
            connector=connector,
            validator=services.validator,
        )

        # Compile and run the graph
        graph = compile_agent_graph(nodes)
        result = graph.invoke({
            "connection_id": body.connection_id,
            "user_request": body.message,
            "goal": body.message,
            "intent": assessment.intent,
            "complexity": assessment.complexity.value,
            "risk": assessment.risk.value,
            "route": assessment.route.value,
            "context": runtime_context,
            "available_capabilities": runtime_context["capabilities"],
            "selected_skills": runtime_context["skills"],
            "selected_tools": runtime_context["tools"],
            "retry_count": 0,
        })

        return InteractionResponse(
            connection_id=body.connection_id,
            user_message=body.message,
            response=result.get("final_response", "No response generated"),
            execution_id=result.get("execution_id"),
            sql=result.get("generated_sql"),
            intent=result.get("intent"),
            execution_result=result.get("execution_result"),
        )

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

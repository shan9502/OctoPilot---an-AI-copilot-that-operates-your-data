"""Pydantic request / response schemas for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

# ── Connections ────────────────────────────────────────────────────────────


class ConnectionCreate(BaseModel):
    """POST /connections request body."""

    name: str = Field(..., min_length=1, max_length=255)
    database_type: str = Field(..., description="postgresql | mysql | ...")
    host: str
    port: int = 5432
    database: str
    user: str
    password: str
    sslmode: str = "prefer"


class ConnectionResponse(BaseModel):
    """Connection response object."""

    id: str
    name: str
    database_type: str
    status: str
    created_at: datetime
    updated_at: datetime


class ConnectionTestResponse(BaseModel):
    """POST /connections/{id}/test response."""

    connection_id: str
    success: bool
    message: str


class DatabaseSyncResponse(BaseModel):
    """Outcome of publishing target database intelligence locally."""

    sync_id: str
    sync_type: str
    status: str
    changed: bool
    schema_version: int
    schema_fingerprint: str
    entities_discovered: int


class DatabaseProfileResponse(BaseModel):
    """Non-secret target database profile known to the agent."""

    database_name: str
    database_type: str
    database_version: str
    server_version: str
    driver_version: str
    capabilities: list[str]
    features: dict[str, Any]
    schema_fingerprint: str


# ── Schema ─────────────────────────────────────────────────────────────────


class SchemaResponse(BaseModel):
    """GET /connections/{id}/schema response."""

    connection_id: str
    schema_id: str
    version: int
    discovery_status: str
    schema_data: dict[str, Any]


class SchemaEnrichRequest(BaseModel):
    """PATCH /schema/{id} request body."""

    entity_name: str | None = None
    field_name: str | None = None
    description: str = ""
    allowed_values: list[str] | None = None


class SchemaImportRequest(BaseModel):
    """POST /connections/{id}/schema/import — JSON body import."""

    schema_data: dict[str, Any]


# ── Interactions ───────────────────────────────────────────────────────────


class InteractionRequest(BaseModel):
    """POST /interactions request body."""

    connection_id: str
    message: str | None = None
    user_message: str | None = None
    conversation_id: str | None = Field(
        default=None,
        description="Continue an existing connection-scoped conversation, if supplied.",
    )

    @model_validator(mode="before")
    @classmethod
    def resolve_message(cls, data: Any) -> Any:
        if isinstance(data, dict):
            msg = data.get("message") or data.get("user_message")
            if not msg:
                raise ValueError("Either 'message' or 'user_message' is required")
            data["message"] = str(msg).strip()
        return data


class TokenUsageDetail(BaseModel):
    """Token usage metrics."""

    input_tokens: int = Field(default=0, description="Input/prompt tokens")
    output_tokens: int = Field(default=0, description="Output/completion tokens")
    total_tokens: int = Field(default=0, description="Total/combined tokens")


class ModelCallUsage(BaseModel):
    """Token usage metrics for an individual model call."""

    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


class InteractionTokenUsage(BaseModel):
    """Consistent token usage envelope containing current interaction and conversation totals."""

    current_interaction: TokenUsageDetail = Field(default_factory=TokenUsageDetail)
    conversation_total: TokenUsageDetail = Field(default_factory=TokenUsageDetail)
    model_calls: list[ModelCallUsage] = Field(default_factory=list)


class InteractionTechnicalDetails(BaseModel):
    """Implementation details for clients that need diagnostics or audit data."""

    execution_id: str | None = None
    sql: str | None = None
    intent: str | None = None
    execution_result: dict[str, Any] | None = None
    approval_id: str | None = None
    approval_status: str | None = None
    safety_report: dict[str, Any] | None = None
    verification_report: dict[str, Any] | None = None
    token_usage: InteractionTokenUsage | None = None
    error: str | None = None


class InteractionResponse(BaseModel):
    """POST /interactions response."""

    connection_id: str
    conversation_id: str
    user_message: str
    response: str
    token_usage: InteractionTokenUsage = Field(default_factory=InteractionTokenUsage)
    technical_details: InteractionTechnicalDetails = Field(default_factory=InteractionTechnicalDetails)


# ── Executions ─────────────────────────────────────────────────────────────


class ExecutionResponse(BaseModel):
    """GET /executions/{id} response."""

    id: str
    connection_id: str
    user_request: str | None
    generated_sql: str | None
    status: str
    rows_affected: int | None
    result_data: Any | None
    duration_ms: float | None
    error: str | None
    created_at: datetime

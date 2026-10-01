"""Pydantic request / response schemas for the API."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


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
    message: str = Field(..., min_length=1)


class InteractionResponse(BaseModel):
    """POST /interactions response."""

    connection_id: str
    user_message: str
    response: str
    execution_id: str | None = None
    sql: str | None = None
    intent: str | None = None
    execution_result: dict[str, Any] | None = None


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

"""Connection management routes."""

from __future__ import annotations

import json
import re

from fastapi import APIRouter, HTTPException

from app.api.schemas.api_schemas import (
    BusinessContextResponse,
    ConnectionCreate,
    ConnectionResponse,
    ConnectionTestResponse,
    ConnectionUpdate,
    DatabaseProfileResponse,
    DatabaseSyncResponse,
    QuickPromptsResponse,
    SchemaResponse,
    TableDataResponse,
)
from app.connectors.sql.postgresql import PostgreSQLConnector
from app.exceptions import ConnectionNotFoundError, SchemaNotFoundError
from app.services import Services


def create_connection_routes(services: Services) -> APIRouter:
    """Create connection routes bound to the service container."""
    router = APIRouter(prefix="/connections", tags=["connections"])

    def _to_response(c) -> ConnectionResponse:
        """Map a ConnectionModel to a ConnectionResponse, including stored metadata."""
        import json as _json
        try:
            meta = _json.loads(c.connection_metadata) if c.connection_metadata else {}
        except Exception:
            meta = {}
        return ConnectionResponse(
            id=c.id,
            name=c.name,
            database_type=c.database_type,
            host=meta.get("host"),
            port=meta.get("port"),
            database=meta.get("database"),
            user=meta.get("user"),
            status=c.status,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )

    def _to_frontend_schema(schema_dict: dict) -> dict:
        """Translate the internal DatabaseSchema dict (entities/fields) to the
        frontend-compatible shape (tables/columns) expected by SchemaData.

        Handles both the raw model_dump() format from DatabaseSchema and the
        JSON stored in the schema_json column.
        """
        # If the dict already has 'tables', it's already in frontend format
        if "tables" in schema_dict and schema_dict["tables"]:
            return schema_dict

        # Translate from internal entities/fields → tables/columns
        tables = []
        for entity in schema_dict.get("entities", []):
            columns = []
            pk_columns = []
            for field in entity.get("fields", []):
                # normalized_type may be a FieldType enum object (from model_dump)
                # or a plain string (from JSON stored in the DB)
                norm_type = field.get("normalized_type", "unknown")
                if hasattr(norm_type, "value"):
                    norm_type = norm_type.value
                columns.append({
                    "name": field.get("name", ""),
                    "data_type": field.get("native_type") or norm_type,
                    "nullable": field.get("nullable", True),
                    "is_primary_key": field.get("primary_key", False),
                    "description": field.get("description", ""),
                })
                if field.get("primary_key"):
                    pk_columns.append(field["name"])

            # Translate relationships on this entity → foreign_keys
            foreign_keys = [
                {
                    "column": rel.get("from_field", ""),
                    "target_table": rel.get("to_entity", ""),
                    "target_column": rel.get("to_field", ""),
                }
                for rel in entity.get("relationships", [])
            ]

            tables.append({
                "name": entity.get("name", ""),
                "schema": entity.get("schema_name", "public"),
                "columns": columns,
                "primary_key": pk_columns,
                "foreign_keys": foreign_keys,
                "description": entity.get("description", ""),
            })

        return {"tables": tables, "metadata": schema_dict.get("metadata", {})}

    @router.post("", response_model=ConnectionResponse, status_code=201)
    def create_connection(body: ConnectionCreate):
        """Register a new database connection."""
        metadata = {
            "host": body.host,
            "port": body.port,
            "database": body.database,
            "user": body.user,
            "sslmode": body.sslmode,
        }
        conn = services.connection_repo.create(
            name=body.name,
            database_type=body.database_type,
            connection_metadata=metadata,
        )
        try:
            services.credentials.put_database_password(conn.id, body.password)
        except Exception:
            # Do not leave a metadata-only connection if the credential store
            # rejected the required secret.
            services.connection_repo.delete(conn.id)
            raise
        return _to_response(conn)

    @router.get("", response_model=list[ConnectionResponse])
    def list_connections():
        """List all registered connections."""
        conns = services.connection_repo.list_all()
        return [_to_response(c) for c in conns]

    @router.get("/{connection_id}", response_model=ConnectionResponse)
    def get_connection(connection_id: str):
        """Get a specific connection."""
        try:
            c = services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")
        return _to_response(c)

    @router.patch("/{connection_id}", response_model=ConnectionResponse)
    def update_connection(connection_id: str, body: ConnectionUpdate):
        """Update a connection's display name."""
        try:
            c = services.connection_repo.update(connection_id, name=body.name)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")
        return _to_response(c)

    @router.post("/{connection_id}/test", response_model=ConnectionTestResponse)
    def test_connection(connection_id: str):
        """Test connectivity to the target database."""
        try:
            services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

        metadata = services.get_connection_metadata(connection_id)
        connector = PostgreSQLConnector()
        try:
            connector.connect(metadata)
            alive = connector.test_connection()
            if alive:
                services.connection_repo.update_status(connection_id, "active")
                services.register_connector(connection_id, connector)
                return ConnectionTestResponse(
                    connection_id=connection_id, success=True, message="Connection successful"
                )
            else:
                connector.disconnect()
                return ConnectionTestResponse(
                    connection_id=connection_id, success=False, message="Connection test failed"
                )
        except Exception as e:
            return ConnectionTestResponse(
                connection_id=connection_id, success=False, message=str(e)
            )

    @router.post("/{connection_id}/discover", response_model=SchemaResponse)
    def discover_schema(connection_id: str):
        """Run automatic schema discovery on the target database."""
        connector = services.get_connector(connection_id)
        if not connector:
            # Try to connect first
            try:
                services.connection_repo.get(connection_id)
            except ConnectionNotFoundError:
                raise HTTPException(status_code=404, detail="Connection not found")

            metadata = services.get_connection_metadata(connection_id)
            connector = PostgreSQLConnector()
            connector.connect(metadata)
            services.register_connector(connection_id, connector)

        services.sync.sync(connector, connection_id, sync_type="fast")
        schema = services.schema_capability.get_schema(connection_id)
        schema_model = services.schema_repo.get_latest(connection_id)

        return SchemaResponse(
            connection_id=connection_id,
            schema_id=schema_model.id,
            version=schema_model.version,
            discovery_status=schema_model.discovery_status,
            schema_data=_to_frontend_schema(schema.model_dump()),
        )

    @router.post("/{connection_id}/sync", response_model=DatabaseSyncResponse)
    def synchronize_database(connection_id: str, deep: bool = False):
        """Refresh local database intelligence; discovery is never done by chat requests."""
        connector = services.get_connector(connection_id)
        if not connector:
            try:
                services.connection_repo.get(connection_id)
            except ConnectionNotFoundError:
                raise HTTPException(status_code=404, detail="Connection not found")
            connector = PostgreSQLConnector()
            connector.connect(services.get_connection_metadata(connection_id))
            services.register_connector(connection_id, connector)
        return DatabaseSyncResponse.model_validate(
            services.sync.sync(connector, connection_id, sync_type="deep" if deep else "fast")
        )

    @router.get("/{connection_id}/profile", response_model=DatabaseProfileResponse)
    def get_database_profile(connection_id: str):
        """Return the local, non-secret database profile used by the agent."""
        profile = services.knowledge.get_database_profile(connection_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="No profile found. Run discovery first.")
        return DatabaseProfileResponse.model_validate(profile)

    @router.get("/{connection_id}/business-context", response_model=BusinessContextResponse)
    def get_business_context(connection_id: str):
        """Return business-oriented understanding of the connected organization."""
        try:
            services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

        ctx = services.knowledge.get_business_context(connection_id)
        return BusinessContextResponse(
            connection_id=connection_id,
            domain=ctx.get("domain", "General Business Operations"),
            domain_key=ctx.get("domain_key", "operations"),
            summary=ctx.get("summary", ""),
            entities=ctx.get("entities", []),
            processes=ctx.get("processes", []),
            kpis=ctx.get("kpis", []),
            quick_prompts=ctx.get("quick_prompts", []),
        )

    @router.get("/{connection_id}/quick-prompts", response_model=QuickPromptsResponse)
    def get_quick_prompts(connection_id: str):
        """Return dynamically generated, context-aware business questions for the connected company."""
        try:
            services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

        ctx = services.knowledge.get_business_context(connection_id)
        return QuickPromptsResponse(
            connection_id=connection_id,
            domain=ctx.get("domain", "General Business Operations"),
            prompts=ctx.get("quick_prompts", []),
        )

    @router.get("/{connection_id}/schema", response_model=SchemaResponse)
    def get_schema(connection_id: str):
        """Get the latest schema for a connection."""
        try:
            schema_model = services.schema_repo.get_latest(connection_id)
        except SchemaNotFoundError:
            raise HTTPException(
                status_code=404,
                detail="No schema found. Run POST /connections/{id}/discover first.",
            )

        return SchemaResponse(
            connection_id=connection_id,
            schema_id=schema_model.id,
            version=schema_model.version,
            discovery_status=schema_model.discovery_status,
            schema_data=_to_frontend_schema(json.loads(schema_model.schema_json)),
        )

    @router.get("/{connection_id}/tables/{table_name}/data", response_model=TableDataResponse)
    def get_table_data(
        connection_id: str,
        table_name: str,
        limit: int = 50,
        offset: int = 0,
    ):
        """Fetch paginated records for a specific table (maximum 50 records per request)."""
        limit = min(max(1, limit), 50)
        offset = max(0, offset)

        connector = services.get_connector(connection_id)
        if not connector:
            try:
                services.connection_repo.get(connection_id)
            except ConnectionNotFoundError:
                raise HTTPException(status_code=404, detail="Connection not found")

            metadata = services.get_connection_metadata(connection_id)
            connector = PostgreSQLConnector()
            connector.connect(metadata)
            services.register_connector(connection_id, connector)

        clean_table = table_name.strip()
        if not re.match(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)?$", clean_table):
            raise HTTPException(status_code=400, detail="Invalid table name")

        count_sql = f"SELECT COUNT(*) FROM {clean_table}"
        try:
            count_res = connector.execute(count_sql, timeout=10)
            total_count = int(list(count_res.rows[0].values())[0]) if count_res.rows else 0
        except Exception:
            total_count = None

        query_sql = f"SELECT * FROM {clean_table} LIMIT {limit} OFFSET {offset}"
        try:
            result = connector.execute(query_sql, timeout=15, max_rows=limit)
            rows = result.rows or []
            return TableDataResponse(
                connection_id=connection_id,
                table=clean_table,
                columns=result.columns,
                rows=rows,
                limit=limit,
                offset=offset,
                total_count=total_count,
                has_more=(offset + len(rows) < total_count) if total_count is not None else (len(rows) >= limit),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to fetch table data: {exc}")

    @router.delete("/{connection_id}", status_code=204)
    def delete_connection(connection_id: str):
        """Delete a connection and its associated data."""
        try:
            services.remove_connector(connection_id)
            services.credentials.delete_database_password(connection_id)
            services.connection_repo.delete(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")

    return router


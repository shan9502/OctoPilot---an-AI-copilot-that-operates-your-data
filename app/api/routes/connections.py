"""Connection management routes."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from app.api.schemas.api_schemas import (
    ConnectionCreate,
    ConnectionResponse,
    ConnectionTestResponse,
    DatabaseProfileResponse,
    DatabaseSyncResponse,
    SchemaResponse,
)
from app.connectors.sql.postgresql import PostgreSQLConnector
from app.exceptions import ConnectionNotFoundError, SchemaNotFoundError
from app.services import Services

router = APIRouter(prefix="/connections", tags=["connections"])


def _get_services() -> Services:
    """Placeholder — overridden by main.py dependency injection."""
    raise RuntimeError("Services not injected")


def create_connection_routes(services: Services) -> APIRouter:
    """Create connection routes bound to the service container."""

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
        return ConnectionResponse(
            id=conn.id,
            name=conn.name,
            database_type=conn.database_type,
            status=conn.status,
            created_at=conn.created_at,
            updated_at=conn.updated_at,
        )

    @router.get("", response_model=list[ConnectionResponse])
    def list_connections():
        """List all registered connections."""
        conns = services.connection_repo.list_all()
        return [
            ConnectionResponse(
                id=c.id,
                name=c.name,
                database_type=c.database_type,
                status=c.status,
                created_at=c.created_at,
                updated_at=c.updated_at,
            )
            for c in conns
        ]

    @router.get("/{connection_id}", response_model=ConnectionResponse)
    def get_connection(connection_id: str):
        """Get a specific connection."""
        try:
            c = services.connection_repo.get(connection_id)
        except ConnectionNotFoundError:
            raise HTTPException(status_code=404, detail="Connection not found")
        return ConnectionResponse(
            id=c.id,
            name=c.name,
            database_type=c.database_type,
            status=c.status,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )

    @router.post("/{connection_id}/test", response_model=ConnectionTestResponse)
    def test_connection(connection_id: str):
        """Test connectivity to the target database."""
        try:
            conn_model = services.connection_repo.get(connection_id)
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
                conn_model = services.connection_repo.get(connection_id)
            except ConnectionNotFoundError:
                raise HTTPException(status_code=404, detail="Connection not found")

            metadata = services.get_connection_metadata(connection_id)
            connector = PostgreSQLConnector()
            connector.connect(metadata)
            services.register_connector(connection_id, connector)

        sync_result = services.sync.sync(connector, connection_id, sync_type="fast")
        schema = services.schema_capability.get_schema(connection_id)
        schema_model = services.schema_repo.get_latest(connection_id)

        return SchemaResponse(
            connection_id=connection_id,
            schema_id=schema_model.id,
            version=schema_model.version,
            discovery_status=schema_model.discovery_status,
            schema_data=schema.model_dump(),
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
            schema_data=json.loads(schema_model.schema_json),
        )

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

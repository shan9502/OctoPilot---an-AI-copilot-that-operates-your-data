"""Repository layer — CRUD operations on platform metadata.

Repositories own all SQLite interaction so the rest of the app never
touches SQLAlchemy sessions directly.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Sequence

from sqlalchemy.orm import Session, sessionmaker

from app.exceptions import ConnectionNotFoundError, ExecutionNotFoundError, SchemaNotFoundError
from app.storage.models import ConnectionModel, ExecutionModel, SchemaModel


class ConnectionRepository:
    """CRUD for database connections."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def create(self, *, name: str, database_type: str, connection_metadata: dict) -> ConnectionModel:
        with self._sf() as s:
            obj = ConnectionModel(
                name=name,
                database_type=database_type,
                connection_metadata=json.dumps(connection_metadata),
                status="pending",
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def get(self, connection_id: str) -> ConnectionModel:
        with self._sf() as s:
            obj = s.get(ConnectionModel, connection_id)
            if obj is None:
                raise ConnectionNotFoundError(f"Connection '{connection_id}' not found")
            return obj

    def list_all(self) -> Sequence[ConnectionModel]:
        with self._sf() as s:
            return list(s.query(ConnectionModel).order_by(ConnectionModel.created_at.desc()).all())

    def update_status(self, connection_id: str, status: str) -> ConnectionModel:
        with self._sf() as s:
            obj = s.get(ConnectionModel, connection_id)
            if obj is None:
                raise ConnectionNotFoundError(f"Connection '{connection_id}' not found")
            obj.status = status
            obj.updated_at = datetime.now(timezone.utc)
            s.commit()
            s.refresh(obj)
            return obj

    def delete(self, connection_id: str) -> None:
        with self._sf() as s:
            obj = s.get(ConnectionModel, connection_id)
            if obj is None:
                raise ConnectionNotFoundError(f"Connection '{connection_id}' not found")
            s.delete(obj)
            s.commit()


class SchemaRepository:
    """CRUD for schema snapshots."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def save(
        self,
        *,
        connection_id: str,
        schema_json: dict,
        discovery_status: str = "complete",
    ) -> SchemaModel:
        with self._sf() as s:
            # Auto-increment version
            latest = (
                s.query(SchemaModel)
                .filter_by(connection_id=connection_id)
                .order_by(SchemaModel.version.desc())
                .first()
            )
            version = (latest.version + 1) if latest else 1

            obj = SchemaModel(
                connection_id=connection_id,
                version=version,
                schema_json=json.dumps(schema_json),
                discovery_status=discovery_status,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def get_latest(self, connection_id: str) -> SchemaModel:
        with self._sf() as s:
            obj = (
                s.query(SchemaModel)
                .filter_by(connection_id=connection_id)
                .order_by(SchemaModel.version.desc())
                .first()
            )
            if obj is None:
                raise SchemaNotFoundError(f"No schema for connection '{connection_id}'")
            return obj

    def get_by_id(self, schema_id: str) -> SchemaModel:
        with self._sf() as s:
            obj = s.get(SchemaModel, schema_id)
            if obj is None:
                raise SchemaNotFoundError(f"Schema '{schema_id}' not found")
            return obj

    def update_schema_json(self, schema_id: str, schema_json: dict) -> SchemaModel:
        with self._sf() as s:
            obj = s.get(SchemaModel, schema_id)
            if obj is None:
                raise SchemaNotFoundError(f"Schema '{schema_id}' not found")
            obj.schema_json = json.dumps(schema_json)
            obj.updated_at = datetime.now(timezone.utc)
            s.commit()
            s.refresh(obj)
            return obj


class ExecutionRepository:
    """CRUD for execution history."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def create(
        self,
        *,
        connection_id: str,
        user_request: str | None = None,
        generated_sql: str | None = None,
    ) -> ExecutionModel:
        with self._sf() as s:
            obj = ExecutionModel(
                connection_id=connection_id,
                user_request=user_request,
                generated_sql=generated_sql,
                status="pending",
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def complete(
        self,
        execution_id: str,
        *,
        status: str,
        rows_affected: int | None = None,
        result_json: dict | list | None = None,
        duration_ms: float | None = None,
        error: str | None = None,
    ) -> ExecutionModel:
        with self._sf() as s:
            obj = s.get(ExecutionModel, execution_id)
            if obj is None:
                raise ExecutionNotFoundError(f"Execution '{execution_id}' not found")
            obj.status = status
            obj.rows_affected = rows_affected
            obj.result_json = json.dumps(result_json) if result_json is not None else None
            obj.duration_ms = duration_ms
            obj.error = error
            s.commit()
            s.refresh(obj)
            return obj

    def get(self, execution_id: str) -> ExecutionModel:
        with self._sf() as s:
            obj = s.get(ExecutionModel, execution_id)
            if obj is None:
                raise ExecutionNotFoundError(f"Execution '{execution_id}' not found")
            return obj

    def list_by_connection(self, connection_id: str, *, limit: int = 50) -> Sequence[ExecutionModel]:
        with self._sf() as s:
            return list(
                s.query(ExecutionModel)
                .filter_by(connection_id=connection_id)
                .order_by(ExecutionModel.created_at.desc())
                .limit(limit)
                .all()
            )

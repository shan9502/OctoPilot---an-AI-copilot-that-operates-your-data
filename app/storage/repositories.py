"""Repository layer — CRUD operations on platform metadata.

Repositories own all SQLite interaction so the rest of the app never
touches SQLAlchemy sessions directly.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from app.exceptions import ConnectionNotFoundError, ExecutionNotFoundError, SchemaNotFoundError
from app.storage.models import (
    AnalyticsRecordModel,
    ApprovalModel,
    ConnectionModel,
    ConversationMessageModel,
    ConversationModel,
    DatabaseEntityModel,
    DatabaseInferenceModel,
    DatabaseProfileModel,
    DatabaseRelationshipModel,
    DatabaseSyncRunModel,
    ExecutionModel,
    SchemaModel,
)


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
            obj.updated_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj

    def update(self, connection_id: str, *, name: str | None = None) -> ConnectionModel:
        with self._sf() as s:
            obj = s.get(ConnectionModel, connection_id)
            if obj is None:
                raise ConnectionNotFoundError(f"Connection '{connection_id}' not found")
            if name is not None:
                obj.name = name
            obj.updated_at = datetime.now(UTC)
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
            obj.updated_at = datetime.now(UTC)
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
            try:
                obj.result_json = json.dumps(result_json, default=str) if result_json is not None else None
            except Exception as dump_err:
                logger.warning("Failed to serialize execution result_json: %s", dump_err)
                obj.result_json = json.dumps({"serialization_error": str(dump_err)})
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


class DatabaseKnowledgeRepository:
    """Persistence boundary for the local database-world model.

    Facts are projections of canonical schema discovery.  Inferences use a
    different table so generated semantics can never silently become facts.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get_profile(self, connection_id: str) -> DatabaseProfileModel | None:
        with self._sf() as s:
            return s.query(DatabaseProfileModel).filter_by(connection_id=connection_id).one_or_none()

    def upsert_profile(self, connection_id: str, profile: dict) -> DatabaseProfileModel:
        with self._sf() as s:
            obj = s.query(DatabaseProfileModel).filter_by(connection_id=connection_id).one_or_none()
            if obj is None:
                obj = DatabaseProfileModel(connection_id=connection_id, database_type=profile["database_type"])
                s.add(obj)
            for key in (
                "database_name", "database_type", "database_version", "server_version",
                "driver_version", "schema_fingerprint",
            ):
                if key in profile:
                    setattr(obj, key, profile[key] or "")
            obj.capabilities_json = json.dumps(profile.get("capabilities", []))
            obj.features_json = json.dumps(profile.get("features", {}))
            obj.updated_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj

    def start_sync(self, connection_id: str, sync_type: str, fingerprint_before: str = "") -> DatabaseSyncRunModel:
        with self._sf() as s:
            obj = DatabaseSyncRunModel(
                connection_id=connection_id,
                sync_type=sync_type,
                fingerprint_before=fingerprint_before,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def finish_sync(
        self, sync_id: str, *, status: str, fingerprint_after: str = "", entities_discovered: int = 0,
        error: str | None = None,
    ) -> DatabaseSyncRunModel:
        with self._sf() as s:
            obj = s.get(DatabaseSyncRunModel, sync_id)
            if obj is None:
                raise ValueError(f"Sync run '{sync_id}' not found")
            obj.status = status
            obj.fingerprint_after = fingerprint_after
            obj.entities_discovered = entities_discovered
            obj.error = error
            obj.completed_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj

    def replace_authoritative_graph(self, connection_id: str, schema_version: int, schema_json: dict) -> None:
        """Atomically replace the searchable graph projection for a new snapshot."""
        with self._sf() as s:
            s.query(DatabaseEntityModel).filter_by(connection_id=connection_id).delete()
            s.query(DatabaseRelationshipModel).filter_by(connection_id=connection_id).delete()
            for entity in schema_json.get("entities", []):
                s.add(DatabaseEntityModel(
                    connection_id=connection_id,
                    schema_version=schema_version,
                    namespace=entity.get("schema_name", "public"),
                    name=entity["name"],
                    entity_type=entity.get("entity_type", "table"),
                    metadata_json=json.dumps(entity),
                ))
                for relationship in entity.get("relationships", []):
                    s.add(DatabaseRelationshipModel(
                        connection_id=connection_id,
                        schema_version=schema_version,
                        from_entity=relationship["from_entity"],
                        from_field=relationship["from_field"],
                        to_entity=relationship["to_entity"],
                        to_field=relationship["to_field"],
                        relationship_type=relationship.get("relationship_type", "many_to_one"),
                    ))
            for relationship in schema_json.get("relationships", []):
                s.add(DatabaseRelationshipModel(
                    connection_id=connection_id,
                    schema_version=schema_version,
                    from_entity=relationship["from_entity"],
                    from_field=relationship["from_field"],
                    to_entity=relationship["to_entity"],
                    to_field=relationship["to_field"],
                    relationship_type=relationship.get("relationship_type", "many_to_one"),
                ))
            s.commit()

    def list_entities(self, connection_id: str) -> list[DatabaseEntityModel]:
        with self._sf() as s:
            return list(s.query(DatabaseEntityModel).filter_by(connection_id=connection_id).order_by(DatabaseEntityModel.name).all())

    def list_relationships(self, connection_id: str, table_name: str | None = None) -> list[DatabaseRelationshipModel]:
        with self._sf() as s:
            query = s.query(DatabaseRelationshipModel).filter_by(connection_id=connection_id)
            if table_name:
                query = query.filter(
                    (DatabaseRelationshipModel.from_entity == table_name)
                    | (DatabaseRelationshipModel.to_entity == table_name)
                )
            return list(query.all())

    def add_inference(
        self, connection_id: str, *, subject_type: str, subject_name: str, inference_type: str,
        value: str, confidence: float, source: str = "heuristic",
    ) -> DatabaseInferenceModel:
        with self._sf() as s:
            obj = DatabaseInferenceModel(
                connection_id=connection_id, subject_type=subject_type, subject_name=subject_name,
                inference_type=inference_type, value=value, confidence=confidence, source=source,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj


class ConversationRepository:
    """Persistence operations for connection-scoped chat continuity."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def create(self, connection_id: str) -> ConversationModel:
        with self._sf() as s:
            obj = ConversationModel(connection_id=connection_id)
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def get(self, conversation_id: str, *, connection_id: str | None = None) -> ConversationModel:
        with self._sf() as s:
            obj = s.get(ConversationModel, conversation_id)
            if obj is None or (connection_id is not None and obj.connection_id != connection_id):
                raise ValueError("Conversation was not found for this connection")
            return obj

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        analytics_json: str | None = None,
    ) -> ConversationMessageModel:
        if role not in {"user", "assistant"}:
            raise ValueError("Conversation message role must be user or assistant")
        with self._sf() as s:
            obj = ConversationMessageModel(
                conversation_id=conversation_id,
                role=role,
                content=content,
                analytics_json=analytics_json,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def update_summary(self, conversation_id: str, summary: str) -> ConversationModel:
        with self._sf() as s:
            obj = s.get(ConversationModel, conversation_id)
            if obj is None:
                raise ValueError("Conversation was not found")
            obj.summary = summary
            obj.updated_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj

    def add_token_usage(
        self,
        conversation_id: str,
        *,
        input_tokens: int,
        output_tokens: int,
        total_tokens: int,
    ) -> ConversationModel:
        with self._sf() as s:
            obj = s.get(ConversationModel, conversation_id)
            if obj is None:
                raise ValueError("Conversation was not found")
            obj.total_input_tokens = (obj.total_input_tokens or 0) + input_tokens
            obj.total_output_tokens = (obj.total_output_tokens or 0) + output_tokens
            obj.total_tokens = (obj.total_tokens or 0) + total_tokens
            obj.updated_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj

    def list_by_connection(self, connection_id: str, *, limit: int = 50) -> Sequence[ConversationModel]:
        """Return recent conversations for a connection, newest first."""
        with self._sf() as s:
            return list(
                s.query(ConversationModel)
                .filter_by(connection_id=connection_id)
                .order_by(ConversationModel.updated_at.desc())
                .limit(limit)
                .all()
            )

    def get_messages(self, conversation_id: str) -> Sequence[ConversationMessageModel]:
        """Return all messages for a conversation in chronological order."""
        with self._sf() as s:
            return list(
                s.query(ConversationMessageModel)
                .filter_by(conversation_id=conversation_id)
                .order_by(ConversationMessageModel.created_at.asc())
                .all()
            )


class ApprovalRepository:
    """Stores only exact, validated proposed mutations for later confirmation."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def create(
        self, *, connection_id: str, conversation_id: str, proposed_sql: str,
        user_facing_description: str,
    ) -> ApprovalModel:
        with self._sf() as s:
            obj = ApprovalModel(
                connection_id=connection_id,
                conversation_id=conversation_id,
                proposed_sql=proposed_sql,
                user_facing_description=user_facing_description,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def get_pending(self, conversation_id: str) -> ApprovalModel | None:
        with self._sf() as s:
            return (
                s.query(ApprovalModel)
                .filter_by(conversation_id=conversation_id, status="pending")
                .order_by(ApprovalModel.created_at.desc())
                .first()
            )

    def get_latest_pending_for_connection(self, connection_id: str) -> ApprovalModel | None:
        with self._sf() as s:
            return (
                s.query(ApprovalModel)
                .filter_by(connection_id=connection_id, status="pending")
                .order_by(ApprovalModel.created_at.desc())
                .first()
            )

    def resolve(self, approval_id: str, status: str) -> ApprovalModel:
        if status not in {"approved", "cancelled", "expired", "failed"}:
            raise ValueError("Invalid approval status")
        with self._sf() as s:
            obj = s.get(ApprovalModel, approval_id)
            if obj is None:
                raise ValueError("Approval was not found")
            obj.status = status
            obj.resolved_at = datetime.now(UTC)
            s.commit()
            s.refresh(obj)
            return obj


class AnalyticsRepository:
    """Stores and queries durable analytical execution records."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def create(
        self,
        *,
        connection_id: str,
        conversation_id: str | None = None,
        execution_id: str | None = None,
        user_request: str,
        status: str = "success",
        schema_version: str = "analytics.v1",
        analytics_json: str,
    ) -> AnalyticsRecordModel:
        with self._sf() as s:
            obj = AnalyticsRecordModel(
                connection_id=connection_id,
                conversation_id=conversation_id,
                execution_id=execution_id,
                user_request=user_request,
                status=status,
                schema_version=schema_version,
                analytics_json=analytics_json,
            )
            s.add(obj)
            s.commit()
            s.refresh(obj)
            return obj

    def get(self, record_id: str) -> AnalyticsRecordModel:
        with self._sf() as s:
            obj = s.get(AnalyticsRecordModel, record_id)
            if obj is None:
                raise ValueError(f"Analytics record '{record_id}' not found")
            return obj

    def list_by_conversation(self, conversation_id: str) -> Sequence[AnalyticsRecordModel]:
        with self._sf() as s:
            return list(
                s.query(AnalyticsRecordModel)
                .filter_by(conversation_id=conversation_id)
                .order_by(AnalyticsRecordModel.created_at.asc())
                .all()
            )

    def list_by_connection(self, connection_id: str, *, limit: int = 50) -> Sequence[AnalyticsRecordModel]:
        with self._sf() as s:
            return list(
                s.query(AnalyticsRecordModel)
                .filter_by(connection_id=connection_id)
                .order_by(AnalyticsRecordModel.created_at.desc())
                .limit(limit)
                .all()
            )


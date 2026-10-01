"""Schema capability — schema operations independent of agent framework."""

from __future__ import annotations

import json

from app.connectors.base import DatabaseConnector
from app.schema.discovery.engine import SchemaDiscoveryEngine
from app.schema.models import DatabaseSchema
from app.schema.retrieval import SchemaRetriever
from app.storage.repositories import SchemaRepository


class SchemaCapability:
    """High-level schema operations: discovery, retrieval, enrichment."""

    def __init__(
        self,
        schema_repo: SchemaRepository,
        discovery_engine: SchemaDiscoveryEngine,
        retriever: SchemaRetriever,
    ) -> None:
        self._repo = schema_repo
        self._engine = discovery_engine
        self._retriever = retriever

    def discover(self, connector: DatabaseConnector, connection_id: str) -> DatabaseSchema:
        """Run automatic schema discovery and persist."""
        return self._engine.discover_and_store(
            connector=connector,
            connection_id=connection_id,
        )

    def get_schema(self, connection_id: str) -> DatabaseSchema:
        """Load the latest schema for a connection."""
        return self._engine.get_schema(connection_id)

    def get_schema_context(
        self,
        connection_id: str,
        user_request: str,
        business_context: dict[str, Any] | None = None,
    ) -> str:
        """Return formatted schema text relevant to a user request."""
        schema = self.get_schema(connection_id)
        return self._retriever.retrieve(schema, user_request, business_context=business_context)

    def update_entity_description(
        self,
        schema_id: str,
        entity_name: str,
        description: str,
    ) -> None:
        """Update the business description for an entity."""
        model = self._repo.get_by_id(schema_id)
        schema_dict = json.loads(model.schema_json)
        for ent in schema_dict.get("entities", []):
            if ent["name"] == entity_name:
                ent["description"] = description
                break
        self._repo.update_schema_json(schema_id, schema_dict)

    def update_field_description(
        self,
        schema_id: str,
        entity_name: str,
        field_name: str,
        *,
        description: str = "",
        allowed_values: list[str] | None = None,
    ) -> None:
        """Update business description / allowed values for a field."""
        model = self._repo.get_by_id(schema_id)
        schema_dict = json.loads(model.schema_json)
        for ent in schema_dict.get("entities", []):
            if ent["name"] == entity_name:
                for fld in ent.get("fields", []):
                    if fld["name"] == field_name:
                        if description:
                            fld["description"] = description
                        if allowed_values is not None:
                            fld["allowed_values"] = allowed_values
                        break
                break
        self._repo.update_schema_json(schema_id, schema_dict)

"""Read API for the agent's database world model.

Agent nodes should use this service instead of querying SQLite models.  The
target database remains authoritative; this service serves the most recently
published, versioned knowledge snapshot.
"""

from __future__ import annotations

import json
from typing import Any

from app.schema.models import DatabaseSchema
from app.schema.retrieval import SchemaRetriever
from app.storage.repositories import DatabaseKnowledgeRepository, SchemaRepository


class DatabaseKnowledgeService:
    """High-level lookup operations over local database intelligence."""

    def __init__(
        self,
        knowledge_repo: DatabaseKnowledgeRepository,
        schema_repo: SchemaRepository,
        retriever: SchemaRetriever | None = None,
    ) -> None:
        self._knowledge_repo = knowledge_repo
        self._schema_repo = schema_repo
        self._retriever = retriever or SchemaRetriever()

    def get_database_profile(self, connection_id: str) -> dict[str, Any] | None:
        profile = self._knowledge_repo.get_profile(connection_id)
        if profile is None:
            return None
        return {
            "database_name": profile.database_name,
            "database_type": profile.database_type,
            "database_version": profile.database_version,
            "server_version": profile.server_version,
            "driver_version": profile.driver_version,
            "capabilities": json.loads(profile.capabilities_json),
            "features": json.loads(profile.features_json),
            "schema_fingerprint": profile.schema_fingerprint,
        }

    def get_table(self, connection_id: str, table_name: str) -> dict[str, Any] | None:
        for entity in self._knowledge_repo.list_entities(connection_id):
            if entity.name.lower() == table_name.lower():
                return json.loads(entity.metadata_json)
        return None

    def search_tables(self, connection_id: str, query: str) -> list[dict[str, Any]]:
        """Deterministic local retrieval; replace or augment with vectors later."""
        terms = {term.lower() for term in query.replace("_", " ").split() if len(term) > 1}
        matches: list[tuple[int, dict[str, Any]]] = []
        for entity in self._knowledge_repo.list_entities(connection_id):
            data = json.loads(entity.metadata_json)
            haystack = " ".join(
                [entity.name, data.get("description", "")]
                + [field.get("name", "") for field in data.get("fields", [])]
            ).lower().replace("_", " ")
            score = sum(term in haystack for term in terms)
            if score:
                matches.append((score, data))
        return [data for _, data in sorted(matches, key=lambda match: (-match[0], match[1]["name"]))]

    def search_columns(self, connection_id: str, query: str) -> list[dict[str, Any]]:
        terms = {term.lower() for term in query.replace("_", " ").split() if len(term) > 1}
        results: list[dict[str, Any]] = []
        for entity in self._knowledge_repo.list_entities(connection_id):
            data = json.loads(entity.metadata_json)
            for field in data.get("fields", []):
                if any(term in field.get("name", "").lower().replace("_", " ") for term in terms):
                    results.append({"table": entity.name, **field})
        return results

    def get_relationships(self, connection_id: str, table_name: str) -> list[dict[str, str]]:
        return [
            {
                "from_entity": rel.from_entity,
                "from_field": rel.from_field,
                "to_entity": rel.to_entity,
                "to_field": rel.to_field,
                "relationship_type": rel.relationship_type,
            }
            for rel in self._knowledge_repo.list_relationships(connection_id, table_name)
        ]

    def get_related_tables(self, connection_id: str, table_name: str) -> list[str]:
        related = set()
        for rel in self._knowledge_repo.list_relationships(connection_id, table_name):
            related.add(rel.to_entity if rel.from_entity == table_name else rel.from_entity)
        return sorted(related)

    def get_relevant_schema(self, connection_id: str, goal: str) -> str:
        """Return stored schema context; never trigger target DB discovery."""
        snapshot = self._schema_repo.get_latest(connection_id)
        schema = DatabaseSchema.model_validate(json.loads(snapshot.schema_json))
        return self._retriever.retrieve(schema, goal)

    def get_database_capabilities(self, connection_id: str) -> list[str]:
        profile = self.get_database_profile(connection_id)
        return profile["capabilities"] if profile else []
